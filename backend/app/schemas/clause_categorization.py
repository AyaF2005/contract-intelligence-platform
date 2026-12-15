from pydantic import BaseModel

from app.documents.enums import ClauseCategory


class ClauseCategoryAssignment(BaseModel):
    index: int
    category: ClauseCategory


class ClauseCategoryBatchResponse(BaseModel):
    assignments: list[ClauseCategoryAssignment]
