from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.documents.enums import (
    FindingType,
    Severity,
)
from app.schemas.health_score import (
    HealthScoreBreakdown,
    HealthScoreContributor,
    HealthScoreHistoryPoint,
    HealthScoreResponse,
)

NOW = datetime(
    2026,
    9,
    2,
    12,
    0,
    tzinfo=timezone.utc,
)


def a_contributor() -> HealthScoreContributor:
    return HealthScoreContributor(
        finding_id="finding-1",
        finding_type=(FindingType.RISKY_LANGUAGE),
        category="Termination Rights",
        severity=Severity.HIGH,
        deduction=25,
        explanation=("The clause allows immediate termination without notice."),
        suggested_wording=("Require 30 days' written notice."),
    )


def test_health_score_response_contains_breakdown():
    response = HealthScoreResponse(
        contract_id="contract-1",
        version_id="version-1",
        score=75,
        rating="good",
        recommendation=("Require written notice before termination."),
        breakdown=HealthScoreBreakdown(
            high_risks=1,
            medium_risks=0,
            low_risks=0,
            missing_protections=0,
            total_deduction=25,
            contributors=[a_contributor()],
        ),
        history=[
            HealthScoreHistoryPoint(
                run_id="run-1",
                score=75,
                rating="good",
                calculated_at=NOW,
            )
        ],
        generated_at=NOW,
    )

    assert response.score == 75
    assert response.rating == "good"
    assert response.breakdown.total_deduction == 25
    assert response.history[0].run_id == "run-1"


@pytest.mark.parametrize(
    "score",
    [-1, 101],
)
def test_health_score_must_be_between_zero_and_100(
    score,
):
    with pytest.raises(ValidationError):
        HealthScoreHistoryPoint(
            run_id="run-1",
            score=score,
            rating="critical",
            calculated_at=NOW,
        )


def test_contributor_deduction_cannot_be_negative():
    with pytest.raises(ValidationError):
        HealthScoreContributor(
            finding_id="finding-1",
            finding_type=(FindingType.MISSING_PROTECTION),
            category="Liability Cap",
            severity=Severity.MEDIUM,
            deduction=-10,
            explanation=("The agreement has no liability cap."),
        )
