from typing import Literal

from pydantic import BaseModel, Field

from app.documents.enums import (
    FindingType,
    Severity,
)

ExplanationFindingType = Literal[
    FindingType.RISKY_LANGUAGE,
    FindingType.UNFAIR_LANGUAGE,
    FindingType.MISSING_PROTECTION,
]


class ExplanationInputFinding(BaseModel):
    finding_type: ExplanationFindingType
    category: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )
    severity: Severity
    evidence: str | None = Field(
        default=None,
        min_length=1,
    )


class FindingExplanation(BaseModel):
    finding_index: int = Field(..., ge=0)
    explanation: str = Field(
        ...,
        min_length=1,
        max_length=500,
    )


class FindingExplanationResponse(BaseModel):
    explanations: list[FindingExplanation]
