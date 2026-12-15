"""
Human review of missing-clause findings: Accept / Reject / Override (US 204).

Mirrors ``services.finding_decisions`` (risk findings), with one structural
difference: a missing-clause finding is a DERIVED fact (a category absent from
``present_categories``), not a stored row with its own id, so there is no
finding document to load and validate the request against. Instead the caller
(the route) resolves the version currently under review and passes its
``run_id`` / ``contract_type`` as the context this decision is made against --
the "receipt" a later GET compares to the version's then-current context to
detect a decision that no longer applies (Story 204's re-review requirement).
"""

from typing import Any

from app.data_access.missing_clause_decisions import upsert_decision
from app.documents.enums import ClauseCategory, ContractType, DecisionType, FindingStatus
from app.documents.shapes import MissingClauseDecision, utc_now
from app.schemas.missing_clauses import MissingClauseDecisionRequest

DECISION_STATUSES = {
    DecisionType.ACCEPT: FindingStatus.ACCEPTED,
    DecisionType.REJECT: FindingStatus.REJECTED,
    DecisionType.OVERRIDE: FindingStatus.OVERRIDDEN,
}


def apply_missing_clause_decision(
    organization_id: str,
    contract_id: str,
    version_id: str,
    run_id: str,
    contract_type: ContractType,
    category: ClauseCategory,
    user_id: str,
    request: MissingClauseDecisionRequest,
) -> dict[str, Any]:
    """Record an Editor's decision on one missing-clause category.

    Builds this decision's audit entry (stamping who/when and the run/
    contract-type context it was made against) and persists it via
    ``upsert_decision``, which creates the category's decision document on
    the first decision and appends to its history on every one after.
    """
    status = DECISION_STATUSES[request.decision]
    entry = MissingClauseDecision(
        decision=request.decision,
        decided_by=user_id,
        decided_at=utc_now(),
        override_value=request.override_value,
        justification=request.justification,
        run_id=run_id,
        contract_type=contract_type,
    )

    return upsert_decision(
        organization_id,
        contract_id,
        version_id,
        category,
        status,
        entry,
    )
