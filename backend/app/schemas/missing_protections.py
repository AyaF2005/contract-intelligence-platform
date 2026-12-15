from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.documents.enums import FindingType


class ProtectionId(str, Enum):
    LIABILITY_CAP = "liability_cap"
    TERMINATION_RIGHTS = "termination_rights"
    CONFIDENTIALITY_SURVIVAL = "confidentiality_survival"
    DATA_PROTECTION = "data_protection"
    INDEMNIFICATION = "indemnification"
    GOVERNING_LAW = "governing_law"
    DISPUTE_RESOLUTION = "dispute_resolution"


MissingProtectionFindingType = Literal[FindingType.MISSING_PROTECTION]


class PresentProtection(BaseModel):
    protection_id: ProtectionId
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


class ProtectionBatchResponse(BaseModel):
    context_summary: str = Field(
        ...,
        min_length=1,
        max_length=1000,
    )
    protections: list[PresentProtection]


class ContextReductionResponse(BaseModel):
    context_summary: str = Field(
        ...,
        min_length=1,
        max_length=1000,
    )


class MissingProtectionFinding(BaseModel):
    finding_type: MissingProtectionFindingType
    protection_id: ProtectionId
    category: str = Field(
        ...,
        min_length=1,
        max_length=100,
    )


class MissingProtectionResponse(BaseModel):
    findings: list[MissingProtectionFinding]
