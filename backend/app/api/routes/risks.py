from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from app.core.dependencies import current_organization_id
from app.schemas.risks import RiskIdentificationResponse
from app.services.risk_detection import (
    ContractNotFoundError,
    ContractNotReadyError,
    InvalidRiskResponseError,
    identify_contract_risks,
)

router = APIRouter()


@router.post(
    "/{contract_id}/risks/analyze",
    response_model=RiskIdentificationResponse,
)
def analyze_contract_risks(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    try:
        return identify_contract_risks(
            str(organization_id),
            str(contract_id),
        )
    except ContractNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        ) from error
    except ContractNotReadyError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=("Contract is not ready for risk analysis"),
        ) from error
    except InvalidRiskResponseError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=("Risk analysis returned an invalid response"),
        ) from error
