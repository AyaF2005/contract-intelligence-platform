"""
Deterministic missing-clause detection (US 203) and the read-model merge with
human decisions (US 204).

Compares the canonical ``ClauseCategory`` values a contract of a given
``ContractType`` is expected to contain (``expected_clauses.expected_for``)
against the categories the extracted clauses actually carry, and records each
gap as a persisted finding tied to the clause run.

No model calls: the comparison is pure set arithmetic. ``ContractType.OTHER``
(no profile) and a run that extracted no clauses both produce no findings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.core.cosmos import get_chunks_container
from app.documents.enums import ClauseCategory, ContractType, FindingStatus
from app.documents.shapes import MissingClauseFindingDocument
from app.services.expected_clauses import expected_for

if TYPE_CHECKING:
    from app.services.clause_extraction import ExtractedClause

_NO_LONGER_MISSING_EXPLANATION = (
    "This category was previously flagged as missing but is no longer "
    "detected in the current extraction."
)
_NO_LONGER_MISSING_REASON = "This category is no longer detected as missing."
_CONTRACT_TYPE_CHANGED_REASON = "The contract type has changed since this decision was made."


def present_categories(clauses: list[ExtractedClause]) -> set[ClauseCategory]:
    """The canonical categories the extracted clauses actually cover.

    Built from ``category`` only, never ``raw_type``. ``None`` and
    ``ClauseCategory.OTHER`` carry no specific meaning, so neither counts as
    covering an expected category. Duplicates collapse into the set.
    """
    return {
        clause.category
        for clause in clauses
        if clause.category is not None and clause.category is not ClauseCategory.OTHER
    }


def missing_categories(
    contract_type: ContractType, clauses: list[ExtractedClause]
) -> list[ClauseCategory]:
    """Expected categories that no extracted clause covers.

    Empty for ``ContractType.OTHER`` (no profile) and for a run that extracted
    no clauses -- an empty contract is "not analysed", never "every expected
    clause is missing". Order follows ``ClauseCategory`` definition order so
    ids and findings stay stable across runs.
    """
    if not clauses:
        return []

    expected = expected_for(contract_type)
    if not expected:
        return []

    missing = expected - present_categories(clauses)
    return [category for category in ClauseCategory if category in missing]


def finding_id(version_id: str, run_id: str, category: ClauseCategory) -> str:
    """The deterministic id for one missing-clause finding.

    A re-run writes findings under its own ``run_id``, so a later run never
    collides with or overwrites an earlier run's findings.
    """
    return f"{version_id}-{run_id}-missing-{category.name.lower()}"


def build_findings(
    organization_id: str,
    contract_id: str,
    version_id: str,
    run_id: str,
    contract_type: ContractType,
    categories: list[ClauseCategory],
) -> list[MissingClauseFindingDocument]:
    """One finding document per missing category, in the order given."""
    return [
        MissingClauseFindingDocument(
            id=finding_id(version_id, run_id, category),
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            run_id=run_id,
            category=category,
            contract_type=contract_type,
            explanation=_explanation(category, contract_type),
            status=FindingStatus.OPEN,
        )
        for category in categories
    ]


def save_findings(findings: list[MissingClauseFindingDocument]) -> None:
    """Store this run's missing-clause findings. Purely additive, run-scoped."""
    if not findings:
        return
    container = get_chunks_container()
    for finding in findings:
        container.upsert_item(finding.to_item())


def _explanation(category: ClauseCategory, contract_type: ContractType) -> str:
    return (
        f"No clause categorized as '{category.value}' was found. "
        f"Expected for {contract_type.value} contracts."
    )


def merge_findings_with_decisions(
    findings: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    current_contract_type: ContractType,
) -> list[dict[str, Any]]:
    """Combine the current run's live findings with every decision ever
    recorded for this version, one entry per category (Story 204).

    A category present in both gets the finding's fields plus the decision's
    current state. A category with a decision but no longer among ``findings``
    -- the clause was detected on a later run, or a contract-type correction
    means it is no longer expected -- is NOT dropped: Story 204 requires a
    decision that no longer applies be flagged for re-review, not silently
    kept or dropped, so it is still returned here.

    A missing-clause finding is fully defined by exactly two facts: whether
    the category is still missing, and which contract type expected it. Those
    are the only two things compared for ``needs_re_review`` -- a re-run that
    changes neither must not re-flag a decision an Editor already made, or
    every re-extraction would nag Editors about calls that are still correct.
    ``decided_run_id`` is intentionally NOT part of that comparison.

    Ordering: findings first (already ``ORDER BY category`` from the query),
    then any decisions with no matching finding, in the order they were read.
    """
    findings_by_category = {finding["category"]: finding for finding in findings}
    decisions_by_category = {decision["category"]: decision for decision in decisions}

    merged = [
        _merge_one(category, finding, decisions_by_category.get(category), current_contract_type)
        for category, finding in findings_by_category.items()
    ]
    merged.extend(
        _merge_one(category, None, decision, current_contract_type)
        for category, decision in decisions_by_category.items()
        if category not in findings_by_category
    )
    return merged


def _merge_one(
    category: str,
    finding: dict[str, Any] | None,
    decision: dict[str, Any] | None,
    current_contract_type: ContractType,
) -> dict[str, Any]:
    still_missing = finding is not None
    needs_re_review, re_review_reason = _resolve_re_review(
        still_missing, decision, current_contract_type
    )

    if finding is not None:
        finding_id_, explanation, expected_because = (
            finding["id"],
            finding["explanation"],
            finding["contractType"],
        )
    else:
        # no live finding any more -- fall back to the decision's own stable
        # id and the type it was decided against, so its history is still
        # shown rather than disappearing along with the finding
        finding_id_, explanation, expected_because = (
            decision["id"],
            _NO_LONGER_MISSING_EXPLANATION,
            decision["decidedContractType"],
        )

    latest_decision = decision["decisions"][-1] if decision else None

    return {
        "id": finding_id_,
        "category": category,
        "explanation": explanation,
        "expected_because": expected_because,
        "status": decision["status"] if decision else FindingStatus.OPEN.value,
        "still_missing": still_missing,
        "override_value": decision.get("overrideValue") if decision else None,
        "justification": decision.get("justification") if decision else None,
        "decided_by": latest_decision.get("decidedBy") if latest_decision else None,
        "decided_at": latest_decision.get("decidedAt") if latest_decision else None,
        "needs_re_review": needs_re_review,
        "re_review_reason": re_review_reason,
        "decisions": decision["decisions"] if decision else [],
    }


def _resolve_re_review(
    still_missing: bool,
    decision: dict[str, Any] | None,
    current_contract_type: ContractType,
) -> tuple[bool, str | None]:
    """Whether ``decision`` no longer applies to the finding as it stands now.

    No decision means nothing to re-review. Otherwise: a category no longer
    missing at all takes priority (the check itself no longer applies,
    regardless of why); failing that, a contract-type correction since the
    decision was made means the reasoning behind it may no longer hold even
    though the category still happens to be missing.
    """
    if decision is None:
        return False, None
    if not still_missing:
        return True, _NO_LONGER_MISSING_REASON
    if ContractType(decision["decidedContractType"]) != current_contract_type:
        return True, _CONTRACT_TYPE_CHANGED_REASON
    return False, None
