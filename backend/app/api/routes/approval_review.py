from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.deps import get_current_user
from app.core.dependencies import current_organization_id
from app.data_access.approval_decisions import record_approval_decision
from app.data_access.contracts import get_contract_by_id, get_current_version_for_contract
from app.documents.shapes import utc_now
from app.schemas.approval_review import (
    ApprovalDecisionRecord,
    ApprovalDecisionRequest,
    ApprovalReviewResponse,
)
from app.services.approval_package import generate_approval_package_pdf
from app.services.approval_review import gather_approval_context

router = APIRouter()


@router.get(
    "/{contract_id}/approval-review",
    response_model=ApprovalReviewResponse,
    response_model_by_alias=False,
)
def get_contract_approval_review(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    context = gather_approval_context(str(organization_id), str(contract_id))
    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )
    return context


@router.get("/{contract_id}/approval-review/package")
def get_contract_approval_package(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    organization = str(organization_id)
    requested_contract = str(contract_id)

    contract = get_contract_by_id(organization, requested_contract)
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    context = gather_approval_context(organization, requested_contract)
    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    pdf_bytes = generate_approval_package_pdf(contract["name"], context)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{contract["name"]}-approval-package.pdf"',
        },
    )


@router.post(
    "/{contract_id}/approval-review/decision",
    response_model=ApprovalDecisionRecord,
    response_model_by_alias=False,
)
def decide_contract_approval(
    contract_id: UUID,
    payload: ApprovalDecisionRequest,
    organization_id: UUID = Depends(current_organization_id),
    user: dict[str, Any] = Depends(get_current_user),
):
    organization = str(organization_id)
    requested_contract = str(contract_id)

    version = get_current_version_for_contract(organization, requested_contract)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    return record_approval_decision(
        organization_id=organization,
        contract_id=requested_contract,
        version_id=version["id"],
        decision=payload.decision,
        reason=payload.reason,
        decided_by=user["id"],
        decided_at=utc_now(),
    )
