from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from app.core.dependencies import (
    current_organization_id,
)
from app.data_access.contracts import (
    get_current_version_for_contract,
)
from app.data_access.risk_findings import (
    get_all_risk_findings_for_version,
    get_risk_findings,
)
from app.schemas.health_score import (
    HealthScoreResponse,
)
from app.services.health_score import (
    build_score_history,
    calculate_run_health,
    parse_datetime,
)

router = APIRouter()


@router.get(
    "/{contract_id}/health-score",
    response_model=HealthScoreResponse,
)
def get_contract_health_score(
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
            status_code=(status.HTTP_404_NOT_FOUND),
            detail="Contract not found",
        )

    current_run_id = version.get("currentRiskRunId")
    completed_at_value = version.get("riskAnalysisCompletedAt")

    if current_run_id is None or completed_at_value is None:
        raise HTTPException(
            status_code=(status.HTTP_409_CONFLICT),
            detail=("Health score is not available yet"),
        )

    completed_at = parse_datetime(completed_at_value)

    current_findings = get_risk_findings(
        organization,
        requested_contract,
        version["id"],
        current_run_id,
    )

    all_findings = get_all_risk_findings_for_version(
        organization,
        requested_contract,
        version["id"],
    )

    calculation = calculate_run_health(current_findings)

    history = build_score_history(
        all_findings,
        current_run_id=current_run_id,
        current_completed_at=completed_at,
    )

    return HealthScoreResponse(
        contract_id=requested_contract,
        version_id=version["id"],
        score=calculation.score,
        rating=calculation.rating,
        recommendation=(calculation.recommendation),
        breakdown=calculation.breakdown,
        history=history,
        generated_at=completed_at,
    )
