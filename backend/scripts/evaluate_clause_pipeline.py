"""
Gap 2 -- clause-pipeline stability measurement harness.

Runs the real clause pipeline (extraction -> categorization -> contract-type
classification -> missing-clause detection) against the contract fixtures N
times each, using **real Azure model calls**, and writes a JSON report plus a
printed summary. It never touches Cosmos and never persists anything.

This exists so Wave 2's extraction-prompt changes (clause boundaries, source
labels) can be judged against a measured baseline instead of "it feels more
stable now". Capture a baseline before Problem 1, then re-run and compare.

Because clause boundaries deliberately move between runs (and will move more in
Wave 2), each clause carries a ``text_fingerprint`` -- a hash of its normalized
text -- so the same provision can be aligned across runs even when the numbering
or splitting differs. The fingerprint is measurement support only; it is NOT the
durable clause identity that Problem 8 will introduce.

Usage:
    python scripts/evaluate_clause_pipeline.py --list
    python scripts/evaluate_clause_pipeline.py --fixture mutual-nda --runs 1
    python scripts/evaluate_clause_pipeline.py --runs 10
    python scripts/evaluate_clause_pipeline.py --fixture mutual-nda,g-cloud --runs 20

Needs the same Azure OpenAI environment as the app (AZURE_OPENAI_* settings).
A full run is ~ runs x fixtures x 3 model calls -- start with --runs 1 on one
fixture to check the output before a full baseline.
"""

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

try:
    from app.services.contract_type import classify_contract_type  # noqa: E402

    from app.core.config import settings  # noqa: E402
    from app.documents.enums import CategorizationStatus, ClauseCategory  # noqa: E402
    from app.services.clause_categorization import categorize_clauses  # noqa: E402
    from app.services.clause_extraction import extract_clauses  # noqa: E402
    from app.services.missing_clauses import missing_categories  # noqa: E402
    from app.services.text_extraction import extract_text  # noqa: E402
except ModuleNotFoundError as exc:
    raise SystemExit(
        f"cannot import the app ({exc}). Activate the backend venv first:\n"
        "    source venv/Scripts/activate    # or venv\\Scripts\\activate on cmd\n"
        "and run this from the backend/ directory."
    ) from exc

_FIXTURE_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "contracts"

# short name -> fixture filename. ECsample-scan.pdf is intentionally absent: it
# has no text layer. ec-employment (ECsample.pdf) does have one but its
# extraction quality is borderline -- drop it with --fixture if its numbers are
# dominated by extraction noise rather than pipeline instability.
FIXTURES: dict[str, str] = {
    "mutual-nda": "Example-Mutual-Non-Disclosure-Agreement.pdf",
    "contractor-nda": "NDA__contractors__draft.pdf",
    "dickinson": "dz-agreement-037-nara-dickinson-signed.pdf",
    "g-cloud": "g-cloud-8-framework-agreement.pdf",
    "tenancy": (
        "scottish-government-model-private-residential-tenancy-agreement"
        "-private-rented-sector.pdf"
    ),
    "ec-employment": "ECsample.pdf",
}

_DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "eval_output"

# leading list markers we strip before fingerprinting, so "8.29 Confidentiality"
# and "Confidentiality" hash the same. Covers dotted numbers ("8.29", "9.2.2.1"),
# a plain "1."/"10.", letter/roman markers ("a.", "iv)"), and parenthesised
# markers ("(a)", "(1)"). A bare leading integer with no dot is left alone -- it
# is more often real text ("24 hours notice") than a section marker.
_LEADING_MARKER = re.compile(
    r"^\s*(?:\([0-9a-z]{1,4}\)|[0-9]+(?:\.[0-9]+)+\.?|[0-9]+\.|[a-z]{1,4}[.)])\s+",
    re.IGNORECASE,
)


def fingerprint_text(text: str) -> str:
    """A stable hash of a clause's text for aligning the same provision across runs.

    Normalization: strip a leading numbering/bullet marker, lowercase, collapse
    all whitespace to single spaces, trim. Two runs that split or number a
    provision differently but keep the same wording get the same fingerprint.
    """
    stripped = _LEADING_MARKER.sub("", text)
    normalized = " ".join(stripped.lower().split())
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _git_sha() -> str:
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True
        ).strip()
        dirty = subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=Path(__file__).parent, text=True
        ).strip()
        return f"{sha}-dirty" if dirty else sha
    except Exception:
        return "unknown"


def _load_full_text(fixture_name: str) -> str:
    path = _FIXTURE_DIR / FIXTURES[fixture_name]
    with path.open("rb") as handle:
        return extract_text(handle).text


def _pipeline_pass(full_text: str, run_index: int) -> dict:
    clauses = extract_clauses(full_text)
    categorization = categorize_clauses(clauses)
    clauses = [
        replace(
            clause,
            category=(
                categorization.categories[index]
                if index < len(categorization.categories)
                else ClauseCategory.OTHER
            ),
        )
        for index, clause in enumerate(clauses)
    ]
    contract_type = classify_contract_type(full_text)

    # mirror Problem 7: a failed categorization skips missing-clause detection
    if categorization.status is CategorizationStatus.FAILED:
        missing = []
    else:
        missing = missing_categories(contract_type, clauses)

    return {
        "run": run_index,
        "contract_type": contract_type.value,
        "categorization_status": categorization.status.value,
        "clause_count": len(clauses),
        "missing_findings": [category.value for category in missing],
        "clauses": [
            {
                "order": order,
                "raw_type": clause.raw_type,
                "category": clause.category.value if clause.category else None,
                "text_fingerprint": fingerprint_text(clause.text),
            }
            for order, clause in enumerate(clauses)
        ],
    }


def _run_once(full_text: str, run_index: int, attempts: int = 2) -> dict:
    """One full pipeline pass, retried up to ``attempts`` times on a transport /
    model error so a transient blip doesn't cost a data point. A persistent
    failure is captured as ``{"error": ...}`` and never raised (KeyboardInterrupt
    still propagates)."""
    last_error = ""
    for attempt in range(1, attempts + 1):
        try:
            return _pipeline_pass(full_text, run_index)
        except Exception as exc:  # noqa: BLE001 -- a bad run must not kill the batch
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < attempts:
                print(f"    run {run_index} errored ({last_error}); retrying", flush=True)
    return {"run": run_index, "error": last_error}


def _jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _summarize(runs: list[dict]) -> dict:
    ok = [run for run in runs if "error" not in run]
    errors = [run for run in runs if "error" in run]
    if not ok:
        return {"ok_runs": 0, "errored_runs": len(errors)}

    counts = [run["clause_count"] for run in ok]
    types = Counter(run["contract_type"] for run in ok)
    cat_status = Counter(run["categorization_status"] for run in ok)

    # provision alignment: a fingerprint's category across the runs it appears in
    per_run_fps = [
        {clause["text_fingerprint"]: clause["category"] for clause in run["clauses"]}
        for run in ok
    ]
    all_fps = set().union(*per_run_fps) if per_run_fps else set()
    in_every_run = [fp for fp in all_fps if all(fp in run for run in per_run_fps)]
    stable_category = [
        fp
        for fp in in_every_run
        if len({run[fp] for run in per_run_fps}) == 1
    ]

    missing_sets = [frozenset(run["missing_findings"]) for run in ok]
    modal_missing, modal_missing_n = Counter(missing_sets).most_common(1)[0]
    pairwise = [
        _jaccard(set(x), set(y)) for x, y in combinations(missing_sets, 2)
    ]

    return {
        "ok_runs": len(ok),
        "errored_runs": len(errors),
        "clause_count": {
            "values": counts,
            "distinct": sorted(set(counts)),
            "min": min(counts),
            "max": max(counts),
            "mean": round(statistics.mean(counts), 2),
            "stdev": round(statistics.pstdev(counts), 2) if len(counts) > 1 else 0.0,
        },
        "contract_type": {
            "counts": dict(types),
            "agreement": round(types.most_common(1)[0][1] / len(ok), 3),
        },
        "categorization_status": dict(cat_status),
        "provision_alignment": {
            "distinct_fingerprints_seen": len(all_fps),
            "present_in_every_run": len(in_every_run),
            "same_category_in_every_run": len(stable_category),
            "category_agreement": (
                round(len(stable_category) / len(in_every_run), 3)
                if in_every_run
                else None
            ),
        },
        "missing_findings": {
            "per_run": [sorted(s) for s in missing_sets],
            "modal_set": sorted(modal_missing),
            "modal_agreement": round(modal_missing_n / len(ok), 3),
            "mean_pairwise_jaccard": (
                round(statistics.mean(pairwise), 3) if pairwise else 1.0
            ),
        },
    }


def _print_summary(fixture: str, summary: dict) -> None:
    print(f"\n=== {fixture} ===")
    if not summary.get("ok_runs"):
        print(f"  all {summary['errored_runs']} run(s) errored")
        return
    cc = summary["clause_count"]
    print(
        f"  runs: {summary['ok_runs']} ok, {summary['errored_runs']} errored"
        f"  |  categorization: {summary['categorization_status']}"
    )
    print(
        f"  clause count: {cc['distinct']}  "
        f"(mean {cc['mean']}, stdev {cc['stdev']})"
    )
    ct = summary["contract_type"]
    print(f"  contract type: {ct['counts']}  agreement {ct['agreement']}")
    pa = summary["provision_alignment"]
    print(
        f"  provisions: {pa['present_in_every_run']}/{pa['distinct_fingerprints_seen']} "
        f"in every run, category stable for {pa['same_category_in_every_run']} "
        f"(agreement {pa['category_agreement']})"
    )
    mf = summary["missing_findings"]
    print(
        f"  missing findings: modal {mf['modal_set']} "
        f"(agreement {mf['modal_agreement']}, mean Jaccard {mf['mean_pairwise_jaccard']})"
    )


def _parse_fixtures(raw: str | None) -> list[str]:
    if not raw:
        return list(FIXTURES)
    names = [name.strip() for name in raw.split(",") if name.strip()]
    unknown = [name for name in names if name not in FIXTURES]
    if unknown:
        raise SystemExit(
            f"unknown fixture(s): {', '.join(unknown)}\n"
            f"available: {', '.join(FIXTURES)}"
        )
    return names


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument(
        "--fixture",
        help="comma-separated fixture short names (default: all)",
    )
    parser.add_argument(
        "--runs", type=int, default=5, help="pipeline passes per fixture (default 5)"
    )
    parser.add_argument("--out", type=Path, help="report path (default: eval_output/)")
    parser.add_argument(
        "--list", action="store_true", help="list fixture names and exit"
    )
    args = parser.parse_args()

    if args.list:
        for name, filename in FIXTURES.items():
            print(f"  {name:16} {filename}")
        return

    fixtures = _parse_fixtures(args.fixture)
    started = datetime.now(timezone.utc)
    report = {
        "timestamp": started.isoformat(),
        "git_sha": _git_sha(),
        "model": settings.AZURE_OPENAI_DEPLOYMENT,
        "runs_per_fixture": args.runs,
        "fixtures": {},
    }

    out_path = args.out or (_DEFAULT_OUT_DIR / f"eval-{started:%Y%m%dT%H%M%SZ}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def flush() -> None:
        # write after every run so an interrupt or crash keeps the progress so far
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    try:
        for fixture in fixtures:
            print(f"\n[{fixture}] extracting text...", flush=True)
            full_text = _load_full_text(fixture)
            runs: list[dict] = []
            for run_index in range(1, args.runs + 1):
                print(f"[{fixture}] run {run_index}/{args.runs}", flush=True)
                runs.append(_run_once(full_text, run_index))
                report["fixtures"][fixture] = {
                    "summary": _summarize(runs),
                    "runs": runs,
                }
                flush()
            _print_summary(fixture, report["fixtures"][fixture]["summary"])
    except KeyboardInterrupt:
        print("\ninterrupted -- keeping the partial report", flush=True)
    finally:
        flush()
        print(f"\nreport written to {out_path}")


if __name__ == "__main__":
    main()
