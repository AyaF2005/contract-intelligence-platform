from datetime import (
    datetime,
    timedelta,
    timezone,
)

from app.services.health_score import (
    build_score_history,
    calculate_run_health,
)

NOW = datetime(
    2026,
    9,
    2,
    12,
    0,
    tzinfo=timezone.utc,
)


def finding(
    finding_id: str,
    severity: str,
    *,
    run_id: str = "run-1",
    finding_type: str = "risky_language",
    status: str = "open",
    category: str = "Liability",
    suggested_wording: str | None = None,
    created_at: datetime = NOW,
) -> dict:
    return {
        "id": finding_id,
        "runId": run_id,
        "findingType": finding_type,
        "severity": severity,
        "category": category,
        "explanation": (f"{category} creates contractual risk."),
        "suggestedWording": (suggested_wording),
        "status": status,
        "createdAt": created_at.isoformat(),
    }


def test_calculates_weighted_score():
    calculation = calculate_run_health(
        [
            finding("high-1", "high"),
            finding("medium-1", "medium"),
            finding("low-1", "low"),
        ]
    )

    assert calculation.score == 60
    assert calculation.rating == "concerning"
    assert calculation.breakdown.total_deduction == 40
    assert calculation.breakdown.high_risks == 1
    assert calculation.breakdown.medium_risks == 1
    assert calculation.breakdown.low_risks == 1


def test_rejected_findings_do_not_reduce_score():
    calculation = calculate_run_health(
        [
            finding(
                "rejected-1",
                "high",
                status="rejected",
            )
        ]
    )

    assert calculation.score == 100
    assert calculation.rating == "excellent"
    assert calculation.breakdown.contributors == []


def test_score_never_falls_below_zero():
    calculation = calculate_run_health(
        [
            finding(
                f"high-{index}",
                "high",
            )
            for index in range(10)
        ]
    )

    assert calculation.score == 0
    assert calculation.rating == "critical"
    assert calculation.breakdown.total_deduction == 250


def test_counts_missing_protections():
    calculation = calculate_run_health(
        [
            finding(
                "missing-1",
                "medium",
                finding_type=("missing_protection"),
                category="Liability Cap",
            )
        ]
    )

    assert calculation.score == 90
    assert calculation.breakdown.missing_protections == 1


def test_uses_highest_priority_ai_wording():
    calculation = calculate_run_health(
        [
            finding(
                "low-1",
                "low",
                suggested_wording=("Clarify the notice address."),
            ),
            finding(
                "high-1",
                "high",
                category="Termination",
                suggested_wording=("Require 30 days' written notice before termination."),
            ),
        ]
    )

    assert calculation.recommendation == ("Require 30 days' written notice before termination.")


def test_builds_newest_first_score_history():
    older = NOW - timedelta(days=1)

    history = build_score_history(
        [
            finding(
                "run-1-high",
                "high",
                run_id="run-1",
                created_at=older,
            ),
            finding(
                "run-2-low",
                "low",
                run_id="run-2",
                created_at=NOW,
            ),
        ],
        current_run_id="run-2",
        current_completed_at=NOW,
    )

    assert [point.run_id for point in history] == [
        "run-2",
        "run-1",
    ]
    assert history[0].score == 95
    assert history[1].score == 75


def test_empty_current_run_is_in_history():
    history = build_score_history(
        [],
        current_run_id="empty-run",
        current_completed_at=NOW,
    )

    assert len(history) == 1
    assert history[0].run_id == "empty-run"
    assert history[0].score == 100
    assert history[0].rating == "excellent"
