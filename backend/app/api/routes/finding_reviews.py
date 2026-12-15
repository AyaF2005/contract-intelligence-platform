from typing import Any
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from app.api.deps import get_current_user
from app.core.dependencies import (
    current_organization_id,
)
from app.data_access.contracts import (
    get_current_version_for_contract,
)
from app.data_access.risk_findings import (
    get_risk_findings,
)
from app.schemas.risk_findings import (
    FindingDecisionRequest,
    RiskFindingListResponse,
    RiskFindingResponse,
)
from app.services.finding_decisions import (
    RiskFindingNotFoundError,
    apply_finding_decision,
)

router = APIRouter()


@router.get(
    "/{contract_id}/risks",
    response_model=RiskFindingListResponse,
    response_model_by_alias=False,
)
def list_contract_risk_findings(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    organization = str(organization_id)
    requested_contract = str(contract_id)

    version = get_current_version_for_contract(
        organization,
        requested_contract,
    )

    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    current_run_id = version.get("currentRiskRunId")

    if current_run_id is None:
        return RiskFindingListResponse(findings=[])

    findings = get_risk_findings(
        organization,
        requested_contract,
        version["id"],
        current_run_id,
    )

    return RiskFindingListResponse(findings=[RiskFindingResponse.model_validate(finding) for finding in findings])


@router.patch(
    "/{contract_id}/risks/{finding_id}/decision",
    response_model=RiskFindingResponse,
    response_model_by_alias=False,
)
def decide_contract_risk_finding(
    contract_id: UUID,
    finding_id: str,
    payload: FindingDecisionRequest,
    organization_id: UUID = Depends(current_organization_id),
    user: dict[str, Any] = Depends(get_current_user),
):
    try:
        finding = apply_finding_decision(
            organization_id=str(organization_id),
            contract_id=str(contract_id),
            finding_id=finding_id,
            user_id=user["id"],
            request=payload,
        )
    except RiskFindingNotFoundError as error:
        raise HTTPException(
            status_code=(status.HTTP_404_NOT_FOUND),
            detail="Risk finding not found",
        ) from error

    return RiskFindingResponse.model_validate(finding)
