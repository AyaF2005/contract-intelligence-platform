"""
Splits a contract version's extracted text into its clauses by asking the
OpenAI model, then stores each one against that version. What counts as one
clause is spelled out in ``SYSTEM_PROMPT`` / ``_INSTRUCTIONS`` below: a headed
provision (heading + body to the next same/higher heading) is one clause; with
no headings, split on the top-level numbering; sub-paragraphs stay inside their
parent; a separately headed sub-item is its own clause.

A substantial contract that comes back as a single clause is a degenerate model
response (the whole document as one block); it is retried once and then the run
is failed rather than committed, so categorisation and missing-clause detection
never run on one giant blob (``_extract_clauses_guarded``).

The clause's type label (``raw_type``) is kept exactly as the model returns it
and is never overwritten. Before the clauses are saved, each is also mapped to
one canonical ``ClauseCategory`` (US 200); that mapping lives in
``clause_categorization`` and can only ever add a ``category``, never change
``raw_type`` or ``text``.

Each clause is also linked to the page it starts on in the source PDF (US 201 /
Task 1842). That lookup lives in ``clause_locations``, runs before
categorisation (it depends only on clause text), and never fails the run -- a
clause it cannot place is stored with ``page_number`` None.
"""

import json
import logging
from dataclasses import dataclass, replace
from datetime import timedelta
from uuid import uuid4

from pydantic_core import to_jsonable_python

from app.core.cosmos import get_chunks_container, get_contracts_container
from app.core.openai_client import get_completion
from app.data_access.clauses import delete_superseded_clause_runs
from app.documents.enums import CategorizationStatus, ClauseCategory, ContractType
from app.documents.shapes import (
    ClauseDocument,
    MissingClauseFindingDocument,
    VersionDocument,
    utc_now,
)
from app.services.clause_categorization import categorize_clauses
from app.services.clause_locations import locate_clauses
from app.services.missing_clauses import (
    build_findings,
    missing_categories,
    save_findings,
)

logger = logging.getLogger(__name__)


_SUPERSEDED_RUN_GRACE = timedelta(minutes=30)

# The clause-boundary rules below drive extraction stability -- an undefined
# clause unit let the model re-pick boundaries every run (one fixture varied
# 9..36 clauses on identical text). Keep the numbered rules and _INSTRUCTIONS
# in sync. The "type" label rule is source-faithful on purpose (verbatim
# heading), so the same clause carries the same label every run.
SYSTEM_PROMPT = (
    "You are a contracts analyst. You split a contract into its clauses and "
    "label each one.\n"
    "\n"
    "A clause is an independently identifiable contractual provision, "
    "represented by the document's own explicit legal structure. Apply these "
    "rules in order; the first that decides wins:\n"
    "1. A heading (for example 'Confidentiality', 'Termination and "
    "Suspension', 'Insurance') together with the text beneath it, down to the "
    "next heading of the same or higher level, is ONE clause -- whether or not "
    "the heading carries a number.\n"
    "2. If the contract has no headings, split on its top-level numbered items "
    "(1, 2, 3, ...). One top-level number is one clause, including all of its "
    "sub-points.\n"
    "3. Sub-paragraphs that elaborate, enumerate, or condition their parent "
    "(2.1, 2.1.1, (a), (i), a definitions list, a list of termination "
    "triggers) stay INSIDE that parent clause. Do not return them as separate "
    "clauses.\n"
    "4. Exception to rule 3: a sub-item that has its OWN heading introducing a "
    "distinct legal topic is its own clause even when its number is deep (for "
    "example '8.29 Confidentiality', '8.30 Communications', '8.32 Insurance').\n"
    "\n"
    "Return the clauses in the order they appear in the document, top to "
    "bottom. Every clause must correspond to a distinct location in the "
    "contract: never return the same provision twice, and never merge two "
    "neighbouring provisions into one. Recitals, the parties block, the "
    "signature block and empty schedules are not clauses."
)


# "type" rule = Problem 2 (source-faithful labels): the heading, verbatim, so
# the same clause carries the same label every run. Was "a short label ... in
# your own words", which guaranteed label drift.
_INSTRUCTIONS = (
    "Split the contract below into its clauses, following the rules you were "
    "given.\n"
    "Respond with ONLY a JSON array, in document order. Each element must be an "
    "object with:\n"
    '  "type": the clause\'s heading, copied EXACTLY as it appears in the '
    "contract -- do not reword, shorten, normalize, translate, or add to it. "
    "Write a short label of your own ONLY when the clause has no heading.\n"
    '  "text": the full, verbatim clause text copied from the contract, '
    "including the clause's heading and every sub-paragraph that belongs to it\n"
    "If the document contains no clauses, return []."
)

_SEPARATOR = "\n\n---\n\n"


class ClauseExtractionError(RuntimeError):
    """The model's response could not be understood as a list of clauses."""


class DegenerateExtractionError(ClauseExtractionError):
    """A substantial contract came back as one clause (or none) -- the model
    returned the whole document as a single block, not a real extraction.
    Retried once, then the run is failed rather than committed (Problem 9)."""


@dataclass(frozen=True)
class ExtractedClause:
    raw_type: str
    text: str
    # the canonical bucket, attached by extract_and_save_clauses after
    # extraction. None straight out of extract_clauses, set before saving.
    category: ClauseCategory | None = None
    # 1-based page this clause starts on in the source PDF (Task 1842),
    # attached by extract_and_save_clauses from clause_locations after
    # extraction. None straight out of extract_clauses, and stays None when
    # the locator finds no confident match.
    page_number: int | None = None


# A contract with real substance that extracts to a single clause (or none) is
# almost always a degenerate model response, not a real result. Committing it
# lets categorisation and missing-clause detection run on one giant blob and
# emit fake findings -- observed: a 32-page lease -> 1 clause -> "Termination,
# Payment Terms missing". ~8000 chars is roughly 3-4 pages of contract text;
# retune against the Gap 2 harness if a genuinely short contract ever trips it.
_DEGENERATE_MIN_CHARS = 8_000
_DEGENERATE_MAX_CLAUSES = 1


def _looks_degenerate(full_text: str, clauses: list[ExtractedClause]) -> bool:
    return (
        len(full_text) >= _DEGENERATE_MIN_CHARS
        and len(clauses) <= _DEGENERATE_MAX_CLAUSES
    )


def extract_clauses(full_text: str) -> list[ExtractedClause]:
    """Ask the model which standard clauses appear in ``full_text``.

    Pure: it calls the model but touches no storage. ``raw_type`` is stored
    exactly as the model returned it -- whitespace is only used to reject a
    blank label, never to trim the stored value.
    """
    prompt = f"{_INSTRUCTIONS}{_SEPARATOR}{full_text}"
    answer = get_completion(prompt, system_prompt=SYSTEM_PROMPT)

    clauses: list[ExtractedClause] = []
    for item in _parse_json_array(answer):
        if not isinstance(item, dict):
            continue
        raw_type = item.get("type")
        text = item.get("text")
        if not isinstance(raw_type, str) or not isinstance(text, str):
            continue
        if not raw_type.strip() or not text.strip():
            continue
        clauses.append(ExtractedClause(raw_type=raw_type, text=text.strip()))
    return clauses


def _parse_json_array(answer: str) -> list:
    text = answer.strip()
    if text.startswith("```"):
        fenced = text.split("```")
        text = fenced[1] if len(fenced) > 1 else text
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[len("json"):]
        text = text.strip()

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as err:
        raise ClauseExtractionError(f"model did not return valid JSON: {err}") from err

    if not isinstance(payload, list):
        raise ClauseExtractionError("model did not return a JSON array of clauses")
    return payload


def save_clauses(
    clauses: list[ExtractedClause],
    version_id: str,
    organization_id: str,
    run_id: str,
) -> None:
    """Store one extraction run's clauses.

    Purely additive: it writes this run's documents under run-scoped IDs and
    never deletes anything, so a concurrent run writing a different ``run_id``
    cannot be overwritten or interleaved with. The run only becomes visible
    once ``_mark_extraction_complete`` points the version at it.
    """
    container = get_chunks_container()
    for order, clause in enumerate(clauses):
        document = ClauseDocument(
            id=f"{version_id}-{run_id}-clause-{order}",
            organization_id=organization_id,
            version_id=version_id,
            run_id=run_id,
            clause_order=order,
            raw_type=clause.raw_type,
            category=clause.category,
            text=clause.text,
            page_number=clause.page_number,
        )
        container.upsert_item(document.to_item())


def extract_and_save_clauses(
    organization_id: str,
    version: dict,
    contract: dict,
) -> list[ExtractedClause]:
    """Extract the clauses from a version's full text and store them.

    ``version`` and ``contract`` are the document dicts (as returned by
    ``get_current_version_for_contract`` / ``get_contract_by_id``). The contract
    type comes from the contract document -- it is set by the classification
    stage of processing (Task 1737), not classified here. Returns the extracted
    clauses.
    """
    run_id = uuid4().hex

    full_text = (version.get("fullText") or "").strip()
    if not full_text:
        logger.warning("version %s has no text to extract clauses from", version["id"])
        clauses: list[ExtractedClause] = []
    else:
        clauses = _extract_clauses_guarded(full_text, version["id"])

    # Resolve each clause's source page before categorisation: page resolution
    # is derived from clause text alone and must not be affected by a
    # categorisation problem (US 201 / Task 1842). Never fails the run -- a
    # clause it cannot place keeps page_number None.
    clauses = locate_clauses(clauses, version["id"], organization_id)

    clauses, categorization_status = _apply_categories(clauses)
    contract_type = _contract_type_of(contract)
    findings = _detect_missing_clauses(
        organization_id, version, run_id, contract_type, clauses, categorization_status
    )

    save_clauses(clauses, version["id"], organization_id, run_id)
    save_findings(findings)
    _mark_extraction_complete(version, run_id, categorization_status)
    _cleanup_superseded_runs(organization_id, version["id"], run_id)
    logger.info(
        "clause run %s stored %d clauses and %d missing-clause findings for version %s",
        run_id,
        len(clauses),
        len(findings),
        version["id"],
    )
    return clauses


def _extract_clauses_guarded(full_text: str, version_id: str) -> list[ExtractedClause]:
    """``extract_clauses`` plus the Problem 9 sanity guard.

    A substantial contract that comes back as one clause (or none) is retried
    once; if it is still degenerate the run is failed with
    ``DegenerateExtractionError`` and nothing is committed -- better a visible
    502 than a stored run that feeds one giant blob to categorisation and
    missing-clause detection and produces fake findings.
    """
    clauses = extract_clauses(full_text)
    if not _looks_degenerate(full_text, clauses):
        return clauses

    logger.warning(
        "degenerate extraction for version %s: %d clause(s) from %d chars; retrying",
        version_id,
        len(clauses),
        len(full_text),
    )
    clauses = extract_clauses(full_text)
    if not _looks_degenerate(full_text, clauses):
        return clauses

    raise DegenerateExtractionError(
        f"extraction returned {len(clauses)} clause(s) for a {len(full_text)}-char "
        "contract, before and after a retry -- refusing to commit a degenerate run"
    )


def _apply_categories(
    clauses: list[ExtractedClause],
) -> tuple[list[ExtractedClause], CategorizationStatus]:
    """Attach a canonical category to each clause before it is saved.

    Categorization must never fail the extraction run (US 200): any error here
    leaves the clauses categorised as ``OTHER`` rather than propagating. The
    per-index fallback also guards against a short result so no clause is
    dropped. The returned status tells the caller whether the categories are
    real or a failure fallback (US 203 must not treat a failed batch's ``OTHER``
    values as "clause not present").
    """
    if not clauses:
        return clauses, CategorizationStatus.SUCCESS

    try:
        categories, status = categorize_clauses(clauses)
    except Exception:
        logger.warning(
            "clause categorization failed for %d clause(s); using Other",
            len(clauses),
            exc_info=True,
        )
        categories, status = [], CategorizationStatus.FAILED

    categorized = [
        replace(
            clause,
            category=categories[index] if index < len(categories) else ClauseCategory.OTHER,
        )
        for index, clause in enumerate(clauses)
    ]
    return categorized, status


def _detect_missing_clauses(
    organization_id: str,
    version: dict,
    run_id: str,
    contract_type: ContractType,
    clauses: list[ExtractedClause],
    categorization_status: CategorizationStatus,
) -> list[MissingClauseFindingDocument]:
    """Build this run's missing-clause finding documents (US 203).

    Pure comparison, no model call. Never fails the run: a detection problem
    leaves no findings rather than propagating, like categorisation and
    classification. ``ContractType.OTHER`` and a run with no clauses both yield
    an empty list.

    Skipped entirely when categorization failed (US 200): without a trustworthy
    category on each clause, ``expected - present`` would report every expected
    clause as missing. The run records ``categorization_status = FAILED`` so the
    API can tell the Editor the check was skipped, not that nothing is missing.
    """
    if categorization_status is CategorizationStatus.FAILED:
        logger.warning(
            "categorization failed for version %s; skipping missing-clause detection",
            version["id"],
        )
        return []

    try:
        categories = missing_categories(contract_type, clauses)
        if not categories:
            return []
        return build_findings(
            organization_id,
            version["contractId"],
            version["id"],
            run_id,
            contract_type,
            categories,
        )
    except Exception:
        logger.warning(
            "missing-clause detection failed for version %s; no findings",
            version["id"],
            exc_info=True,
        )
        return []


def _contract_type_of(contract: dict) -> ContractType:
    """The contract's classified type, read from the contract document.

    Set by the classification stage of processing (Task 1737); this never calls
    the model. A missing or unrecognised value resolves to ``OTHER``, which
    yields no missing-clause findings rather than measuring against a guess.
    """
    raw = contract.get("contractType")
    try:
        return ContractType(raw) if raw else ContractType.OTHER
    except ValueError:
        logger.warning("contract %s has an unknown contract type %r", contract.get("id"), raw)
        return ContractType.OTHER


def _mark_extraction_complete(
    version: dict,
    run_id: str,
    categorization_status: CategorizationStatus,
) -> None:
    """Commit ``run_id`` as the version's active clause set.

    A single version-document upsert -- the atomic commit point for the run.
    Called only after ``save_clauses`` succeeds, so a failed save never marks
    the version complete and never points it at a half-written run. Also stores
    the categorization status for the run (US 200) and stamps
    ``clause_extraction_completed_at`` so the API can tell "ran, found nothing"
    from "never run".
    """
    document = VersionDocument.model_validate(version)
    document.clause_extraction_completed_at = utc_now()
    document.current_clause_run_id = run_id
    document.categorization_status = categorization_status
    get_contracts_container().upsert_item(document.to_item())


def _cleanup_superseded_runs(
    organization_id: str,
    version_id: str,
    current_run_id: str,
) -> None:
    """Best-effort removal of old runs' clause and missing-clause-finding documents.

    Never fails the request, and the grace period means it can only ever
    touch runs that are both not current and too old to still be in flight.
    """
    cutoff = to_jsonable_python(utc_now() - _SUPERSEDED_RUN_GRACE)
    try:
        removed = delete_superseded_clause_runs(
            organization_id, version_id, current_run_id, cutoff
        )
        if removed:
            logger.info(
                "cleaned up %d superseded run documents for version %s",
                removed,
                version_id,
            )
    except Exception:
        logger.warning(
            "failed to clean up superseded clause runs for version %s",
            version_id,
            exc_info=True,
        )
