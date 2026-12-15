"""
Recognising a version by what a contract says rather than what its file is called.

A renamed and edited draft defeats the checks that run before an upload: the
hash differs because the wording changed, and the filename matches nothing. By
then the file is a contract of its own, but it has been read -- its parties,
its governing law and its clauses are all extracted, and those are far harder
to disguise than a filename.

Two signals, cheapest first. Neither attaches anything; they only say which
contract to put the question about.
"""

from typing import Any

from app.data_access.clauses import get_clauses_for_run
from app.data_access.contracts import get_contracts_with_current_versions
from app.data_access.summary import get_summary_for_version
from app.documents.enums import ProcessingStatus, SummaryFieldKey
from app.documents.shapes import ClauseDocument
from app.services.comparison import pair_clauses

# below this the two read as different agreements that happen to share a template
MIN_CLAUSE_OVERLAP = 0.6

# the fields that identify an agreement rather than describe this draft of it
IDENTIFYING_FIELDS = (SummaryFieldKey.PARTIES, SummaryFieldKey.GOVERNING_LAW)


class SimilarVersion:
    """A contract this one reads like a later draft of, and why."""

    def __init__(self, contract_id: str, name: str, next_version: int, reason: str, score: float):
        self.contract_id = contract_id
        self.name = name
        self.next_version = next_version
        self.reason = reason
        self.score = score


def fields_of(organization_id: str, version_id: str) -> dict[str, str]:
    """The identifying summary fields of a version, lowercased for comparison."""
    summary = get_summary_for_version(organization_id, version_id)
    if summary is None:
        return {}

    wanted = {field.value for field in IDENTIFYING_FIELDS}
    found = {}
    for field in summary.get("fields") or []:
        key, value = field.get("key"), field.get("value")
        if key in wanted and value:
            found[key] = " ".join(str(value).split()).lower()

    return found


def clauses_of(organization_id: str, version: dict[str, Any]) -> list[ClauseDocument]:
    """A version's committed clauses, or nothing when extraction never ran."""
    run_id = version.get("currentClauseRunId")
    if not run_id:
        return []

    rows = get_clauses_for_run(organization_id, version["id"], run_id)
    return [ClauseDocument.model_validate(row) for row in rows]


def clause_overlap(left: list[ClauseDocument], right: list[ClauseDocument]) -> float:
    """The share of clauses that pair across the two, 0.0 when either is empty."""
    if not left or not right:
        return 0.0

    pairs = pair_clauses(left, right)
    matched = sum(1 for pair in pairs if pair.left is not None and pair.right is not None)
    # measured against the smaller side, so a contract that merely grew still matches
    return matched / min(len(left), len(right))


def find_similar_contract(
    organization_id: str, contract_id: str, version: dict[str, Any]
) -> SimilarVersion | None:
    """
    The contract this one reads like a later draft of, or None.

    Called once a version has been processed, so everything it needs has
    already been extracted and nothing here costs a model call.
    """
    mine = fields_of(organization_id, version["id"])
    my_clauses = clauses_of(organization_id, version)
    if not my_clauses:
        return None

    contracts, current = get_contracts_with_current_versions(organization_id)

    best: SimilarVersion | None = None
    for contract in contracts:
        if contract["id"] == contract_id:
            continue

        other = current.get(contract["id"])
        if other is None or other.get("processingStatus") != ProcessingStatus.DONE.value:
            continue

        overlap = clause_overlap(my_clauses, clauses_of(organization_id, other))
        if overlap < MIN_CLAUSE_OVERLAP:
            continue

        shared = _shared_fields(mine, fields_of(organization_id, other["id"]))
        if best is None or overlap > best.score:
            best = SimilarVersion(
                contract_id=contract["id"],
                name=contract["name"],
                next_version=int(other.get("versionNumber", 0)) + 1,
                reason=_reason(overlap, shared),
                score=overlap,
            )

    return best


def _shared_fields(mine: dict[str, str], theirs: dict[str, str]) -> list[str]:
    return [key for key, value in mine.items() if theirs.get(key) == value]


def _reason(overlap: float, shared: list[str]) -> str:
    percent = round(overlap * 100)
    if not shared:
        return f"{percent}% of its clauses match"

    named = " and ".join(key.replace("_", " ") for key in sorted(shared))
    return f"{percent}% of its clauses match and it has the same {named}"
