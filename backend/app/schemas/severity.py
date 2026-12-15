from typing import Literal

from pydantic import BaseModel, Field

from app.documents.enums import (
    BusinessImpact,
    FindingType,
    Severity,
)

SeverityFindingType = Literal[
    FindingType.RISKY_LANGUAGE,
    FindingType.UNFAIR_LANGUAGE,
    FindingType.MISSING_PROTECTION,
]


class SeverityInputFinding(BaseModel):
    finding_type: SeverityFindingType
    category: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )
    evidence: str | None = Field(
        default=None,
        min_length=1,
    )


class SeverityAssessment(BaseModel):
    finding_index: int = Field(..., ge=0)
    severity: Severity
    business_impact: BusinessImpact

class SeverityAssessmentResponse(BaseModel):
    assessments: list[SeverityAssessment]
