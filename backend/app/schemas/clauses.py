from uuid import UUID

from pydantic import BaseModel

from app.documents.enums import ClauseCategory


class ClauseResponse(BaseModel):
    # the model's own label, exactly as it was returned (not a validated category)
    raw_type: str
    category: ClauseCategory | None = None
    text: str
    # 1-based page this clause starts on in the source PDF (Task 1842).
    # None when the locator found no confident match, and on clauses
    # extracted before page resolution existed.
    page_number: int | None = None


class ClauseExtractionResponse(BaseModel):
    contract_id: UUID
    version_number: int
    # True once a clause-extraction run has completed for the current version,
    extraction_ran: bool
    clauses: list[ClauseResponse]
