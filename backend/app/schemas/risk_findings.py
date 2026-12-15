from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.documents.enums import (
    BusinessImpact,
    DecisionType,
    FindingStatus,
    FindingType,
    Severity,
)


class FindingDecisionRequest(BaseModel):
    decision: DecisionType
    replacement_wording: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )

    @field_validator(
        "replacement_wording",
        mode="before",
    )
    @classmethod
    def strip_replacement_wording(
        cls,
        value,
    ):
        if isinstance(value, str):
            return value.strip()

        return value

    @model_validator(mode="after")
    def validate_replacement_wording(
        self,
    ):
        if self.decision == DecisionType.OVERRIDE and self.replacement_wording is None:
            raise ValueError("Override decisions require replacement wording")

        if self.decision != DecisionType.OVERRIDE and self.replacement_wording is not None:
            raise ValueError("Replacement wording is only allowed for override decisions")

        return self


class FindingDecisionResponse(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    decision: DecisionType
    decided_by: str
    decided_at: datetime
    replacement_wording: str | None = None


class RiskFindingResponse(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    id: str
    organization_id: str
    contract_id: str
    version_id: str
    finding_type: FindingType
    severity: Severity
    business_impact: BusinessImpact
    category: str
    evidence: str | None = None
    chunk_id: str | None = None
    page_number: int | None = None
    protection_id: str | None = None
    explanation: str
    suggested_wording: str | None = None
    status: FindingStatus
    replacement_wording: str | None = None
    decisions: list[FindingDecisionResponse]
    created_at: datetime


class RiskFindingListResponse(BaseModel):
    findings: list[RiskFindingResponse]
