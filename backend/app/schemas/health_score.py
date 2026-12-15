from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    Field,
)

from app.documents.enums import (
    FindingType,
    Severity,
)

HealthScoreRating = Literal[
    "excellent",
    "good",
    "concerning",
    "critical",
]


class HealthScoreContributor(BaseModel):
    finding_id: str = Field(
        ...,
        min_length=1,
    )
    finding_type: FindingType
    category: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )
    severity: Severity
    deduction: int = Field(
        ...,
        ge=0,
        le=100,
    )
    explanation: str = Field(
        ...,
        min_length=1,
    )
    suggested_wording: str | None = None


class HealthScoreBreakdown(BaseModel):
    high_risks: int = Field(
        ...,
        ge=0,
    )
    medium_risks: int = Field(
        ...,
        ge=0,
    )
    low_risks: int = Field(
        ...,
        ge=0,
    )
    missing_protections: int = Field(
        ...,
        ge=0,
    )
    total_deduction: int = Field(
        ...,
        ge=0,
    )
    contributors: list[HealthScoreContributor]


class HealthScoreHistoryPoint(BaseModel):
    run_id: str = Field(
        ...,
        min_length=1,
    )
    score: int = Field(
        ...,
        ge=0,
        le=100,
    )
    rating: HealthScoreRating
    calculated_at: datetime


class HealthScoreResponse(BaseModel):
    contract_id: str = Field(
        ...,
        min_length=1,
    )
    version_id: str = Field(
        ...,
        min_length=1,
    )
    score: int = Field(
        ...,
        ge=0,
        le=100,
    )
    rating: HealthScoreRating
    recommendation: str = Field(
        ...,
        min_length=1,
    )
    breakdown: HealthScoreBreakdown
    history: list[HealthScoreHistoryPoint]
    generated_at: datetime
