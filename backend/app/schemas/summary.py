from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.documents.enums import SummaryFieldKey


class SummaryFieldResponse(BaseModel):
    key: SummaryFieldKey
    # None means the AI could not find this field -- the client shows a
    # "missing" indicator for it, never a blank or an error
    value: str | None
    page_number: int | None
    edited_by: str | None = None
    edited_at: datetime | None = None


class SummaryResponse(BaseModel):
    contract_id: UUID
    version_number: int
    summary_text: str
    fields: list[SummaryFieldResponse]
    generated_at: datetime


class SummaryFieldUpdateRequest(BaseModel):
    # a blank/whitespace-only value clears the field back to "missing"
    # rather than being rejected -- see edit_summary_field
    value: str | None = None


class FieldEditLogEntry(BaseModel):
    previous_value: str | None
    new_value: str | None
    edited_by: str
    edited_at: datetime


class FieldEditHistoryResponse(BaseModel):
    field_key: SummaryFieldKey
    edits: list[FieldEditLogEntry]
