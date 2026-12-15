import pytest
from pydantic import ValidationError

from app.documents.enums import FindingType
from app.schemas.missing_protections import (
    MissingProtectionFinding,
    MissingProtectionResponse,
    PresentProtection,
    ProtectionId,
)


def test_accepts_missing_protection_finding():
    response = MissingProtectionResponse(
        findings=[
            MissingProtectionFinding(
                finding_type=FindingType.MISSING_PROTECTION,
                protection_id=ProtectionId.LIABILITY_CAP,
                category="Liability Cap",
            )
        ]
    )

    finding = response.findings[0]

    assert finding.finding_type == FindingType.MISSING_PROTECTION
    assert finding.protection_id == ProtectionId.LIABILITY_CAP
    assert finding.category == "Liability Cap"


def test_accepts_present_protection_with_canonical_id():
    protection = PresentProtection(
        protection_id=ProtectionId.LIABILITY_CAP,
        category="Limitation of Liability",
        evidence="Total liability is limited to fees paid.",
        chunk_id="chunk-1",
    )

    assert protection.protection_id == ProtectionId.LIABILITY_CAP
    assert protection.category == "Limitation of Liability"


def test_rejects_unknown_protection_identifier():
    with pytest.raises(ValidationError):
        MissingProtectionFinding(
            finding_type=FindingType.MISSING_PROTECTION,
            protection_id="unknown_protection",
            category="Unknown Protection",
        )
