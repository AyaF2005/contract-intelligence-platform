from typing import Literal

from pydantic import BaseModel, Field

from app.documents.enums import (
    FindingType,
    Severity,
)

SuggestedWordingFindingType = Literal[
    FindingType.RISKY_LANGUAGE,
    FindingType.UNFAIR_LANGUAGE,
    FindingType.MISSING_PROTECTION,
]


class SuggestedWordingInputFinding(BaseModel):
    finding_type: SuggestedWordingFindingType
    category: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )
    severity: Severity
    explanation: str = Field(
        ...,
        min_length=1,
        max_length=500,
    )
    evidence: str | None = Field(
        default=None,
        min_length=1,
    )


class SuggestedWording(BaseModel):
    finding_index: int = Field(..., ge=0)
    suggested_wording: str | None = Field(
        default=None,
        min_length=1,
        max_length=1500,
    )


class SuggestedWordingResponse(BaseModel):
    suggestions: list[SuggestedWording]
