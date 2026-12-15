from datetime import datetime
from typing import Any
from uuid import uuid4

from app.core.cosmos import get_contracts_container
from app.documents.enums import ApprovalDecisionType, DocumentType
from app.documents.shapes import ApprovalDecisionDocument


def record_approval_decision(
    organization_id: str,
    contract_id: str,
    version_id: str,
    decision: ApprovalDecisionType,
    reason: str,
    decided_by: str,
    decided_at: datetime,
) -> dict[str, Any]:
    """Append one row to the approval decision history. Never overwrites
    a previous decision - each decision gets its own id, so the full
    history survives as a real, permanent audit trail."""
    record = ApprovalDecisionDocument(
        id=f"{contract_id}-approval-decision-{uuid4()}",
        organization_id=organization_id,
        contract_id=contract_id,
        version_id=version_id,
        decision=decision,
        reason=reason,
        decided_by=decided_by,
        decided_at=decided_at,
    )
    item = record.to_item()
    get_contracts_container().upsert_item(item)
    return item


def get_approval_decisions_for_contract(
    organization_id: str,
    contract_id: str,
) -> list[dict[str, Any]]:
    """Every approval decision ever made on this contract, newest first -
    the full, real, auditable decision history."""
    rows = list(
        get_contracts_container().query_items(
            query=("SELECT * FROM c WHERE c.type = @type AND c.contractId = @contract_id"),
            parameters=[
                {"name": "@type", "value": DocumentType.APPROVAL_DECISION.value},
                {"name": "@contract_id", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )
    rows.sort(key=lambda row: row["decidedAt"], reverse=True)
    return rows
