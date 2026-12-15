from typing import Any

from app.data_access.risk_findings import (
    get_risk_finding,
    update_finding_decision,
)
from app.documents.enums import (
    DecisionType,
    FindingStatus,
)
from app.documents.shapes import (
    FindingDecision,
    utc_now,
)
from app.schemas.risk_findings import (
    FindingDecisionRequest,
)

DECISION_STATUSES = {
    DecisionType.ACCEPT: FindingStatus.ACCEPTED,
    DecisionType.REJECT: FindingStatus.REJECTED,
    DecisionType.OVERRIDE: FindingStatus.OVERRIDDEN,
    DecisionType.REVERT: FindingStatus.OPEN,
}


class RiskFindingNotFoundError(Exception):
    """The finding does not exist in the requested tenant and contract."""


def apply_finding_decision(
    organization_id: str,
    contract_id: str,
    finding_id: str,
    user_id: str,
    request: FindingDecisionRequest,
) -> dict[str, Any]:
    finding = get_risk_finding(
        organization_id,
        finding_id,
    )

    if finding is None or finding.get("contractId") != contract_id:
        raise RiskFindingNotFoundError

    status = DECISION_STATUSES[request.decision]
    audit_decision = FindingDecision(
        decision=request.decision,
        decided_by=user_id,
        decided_at=utc_now(),
        replacement_wording=(request.replacement_wording),
    )

    return update_finding_decision(
        organization_id,
        finding_id,
        status,
        request.replacement_wording,
        audit_decision,
    )
