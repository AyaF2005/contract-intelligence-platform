from fastapi import APIRouter, Depends, Query

from app.core.config import settings
from app.core.dependencies import TEMPLATE_CONTRACT_IDS, current_organization_id
from app.schemas.contract_intelligence import ContractIntelligenceSummaryResponse
from app.services.contract_intelligence import get_contract_intelligence_summary

router = APIRouter()


@router.get(
    "/intelligence-summary",
    response_model=ContractIntelligenceSummaryResponse,
    response_model_by_alias=False,
)
def get_contracts_intelligence_summary(
    ids: str = Query(..., description="Comma-separated contract IDs"),
    organization_id=Depends(current_organization_id),
):
    """Real health score, risk level, and expiry info for a batch of
    contracts - additive, for the Contracts list page only. Deliberately
    its own endpoint so the core /api/contracts/ list is never touched.
    A public template contract's own organization is used for it
    specifically, since a batch can mix template and non-template ids."""
    contract_ids = [c.strip() for c in ids.split(",") if c.strip()]
    items = [
        get_contract_intelligence_summary(
            str(settings.DEVELOPMENT_ORGANIZATION_ID)
            if contract_id in TEMPLATE_CONTRACT_IDS
            else str(organization_id),
            contract_id,
        )
        for contract_id in contract_ids
    ]
    return ContractIntelligenceSummaryResponse(items=items)
