from datetime import datetime
from typing import Any
from uuid import uuid4

from app.core.cosmos import get_chunks_container
from app.documents.enums import DocumentType, SummaryFieldKey
from app.documents.shapes import SummaryFieldEditDocument


def summary_document_id(version_id: str) -> str:
    # deterministic and unique per version, same convention as clause and
    # page IDs -- a regeneration just overwrites this one document, no
    # delete-then-insert needed since there is exactly one per version
    return f"{version_id}-summary"


def get_summary_for_version(
    organization_id: str,
    version_id: str,
) -> dict[str, Any] | None:
    """The stored summary for one version, or None if it hasn't been
    generated yet (still processing, generation failed, or never run)."""
    rows = list(
        get_chunks_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.SUMMARY.value},
                {"name": "@id", "value": summary_document_id(version_id)},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None


def save_summary_document(organization_id: str, item: dict[str, Any]) -> None:
    """Persist an already-built summary item dict (e.g. from
    SummaryDocument.to_item()). A thin wrapper so callers outside this
    module don't need to import get_chunks_container themselves."""
    get_chunks_container().upsert_item(item)


def record_field_edit(
    organization_id: str,
    contract_id: str,
    version_id: str,
    field_key: SummaryFieldKey,
    previous_value: str | None,
    new_value: str | None,
    edited_by: str,
    edited_at: datetime,
) -> None:
    """Append one row to the edit audit log. Never overwrites a previous
    edit's row -- each edit gets its own id, so the full history survives
    even though SummaryDocument itself only keeps the latest value."""
    edit = SummaryFieldEditDocument(
        id=f"{version_id}-summary-edit-{field_key.value}-{uuid4()}",
        organization_id=organization_id,
        version_id=version_id,
        contract_id=contract_id,
        field_key=field_key,
        previous_value=previous_value,
        new_value=new_value,
        edited_by=edited_by,
        edited_at=edited_at,
    )
    get_chunks_container().upsert_item(edit.to_item())


def get_field_edit_history(
    organization_id: str,
    version_id: str,
    field_key: SummaryFieldKey,
) -> list[dict[str, Any]]:
    """Every edit ever made to one field, oldest first -- the audit trail
    that makes a correction traceable beyond just "what is the value now"."""
    rows = list(
        get_chunks_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND c.versionId = @version_id AND c.fieldKey = @field_key"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.SUMMARY_FIELD_EDIT.value},
                {"name": "@version_id", "value": version_id},
                {"name": "@field_key", "value": field_key.value},
            ],
            partition_key=organization_id,
        )
    )
    rows.sort(key=lambda row: row["editedAt"])
    return rows
