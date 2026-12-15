import pytest
from pydantic import ValidationError

from app.schemas.risks import (
    RiskIdentificationFinding,
)


def test_rejects_finding_types_outside_us_124():
    with pytest.raises(ValidationError):
        RiskIdentificationFinding(
            finding_type="missing_protection",
            category="Termination",
            evidence="No termination protection.",
            chunk_id="chunk-1",
            page_number=1,
        )
