from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.documents.enums import (
    ApprovalDecisionType,
    BusinessImpact,
    FindingType,
    Severity,
)


class ApprovalReviewInputFinding(BaseModel):
    """The minimum an open finding needs to inform the recommendation.

    Deliberately excludes evidence text - the recommendation only needs to
    reason about categories, severities, and impact, not quote the
    contract itself.
    """

    category: str
    severity: Severity
    business_impact: BusinessImpact
    finding_type: FindingType


class ApprovalRecommendationResponse(BaseModel):
    recommendation: str = Field(..., pattern="^(ready|conditional|not_ready)$")
    explanation: str = Field(..., min_length=1, max_length=500)


class ApprovalChecklistItem(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    label: str
    complete: bool


class ApprovalReadiness(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    percent: int
    checklist: list[ApprovalChecklistItem]


class ApprovalIssue(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    finding_id: str
    category: str
    severity: Severity
    page_number: int | None = None
    evidence: str | None = None
    finding_type: FindingType


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalDecisionType
    reason: str = Field(..., min_length=1, max_length=1000)


class ApprovalDecisionRecord(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    decision: ApprovalDecisionType
    reason: str
    decided_by: str
    decided_at: datetime


class ApprovalTimelineEvent(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    label: str
    timestamp: datetime


class ApprovalReviewResponse(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    # None when no risk analysis has ever run for this contract - a real
    # "not yet available" rather than a fabricated recommendation.
    recommendation: str | None = None
    explanation: str | None = None
    health_score: int | None = None
    readiness: ApprovalReadiness
    blocking_issues: list[ApprovalIssue]
    attention_issues: list[ApprovalIssue]
    history: list[ApprovalDecisionRecord]
    processing_timeline: list[ApprovalTimelineEvent]
    