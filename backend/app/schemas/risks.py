from typing import Literal

from pydantic import BaseModel, Field

from app.documents.enums import FindingType

RiskLanguageFindingType = Literal[
    FindingType.RISKY_LANGUAGE,
    FindingType.UNFAIR_LANGUAGE,
]


class RiskIdentificationFinding(BaseModel):
    finding_type: RiskLanguageFindingType
    category: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )
    evidence: str = Field(
        ...,
        min_length=1,
    )
    chunk_id: str = Field(
        ...,
        min_length=1,
    )
    page_number: int | None = None


class RiskIdentificationResponse(BaseModel):
    findings: list[RiskIdentificationFinding]
