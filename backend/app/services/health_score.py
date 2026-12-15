from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.documents.enums import (
    FindingStatus,
    FindingType,
    Severity,
)
from app.schemas.health_score import (
    HealthScoreBreakdown,
    HealthScoreContributor,
    HealthScoreHistoryPoint,
    HealthScoreRating,
)

SEVERITY_DEDUCTIONS = {
    Severity.HIGH: 25,
    Severity.MEDIUM: 10,
    Severity.LOW: 5,
}

SEVERITY_PRIORITY = {
    Severity.HIGH: 0,
    Severity.MEDIUM: 1,
    Severity.LOW: 2,
}

MAX_HISTORY_POINTS = 10


@dataclass(frozen=True)
class HealthScoreCalculation:
    score: int
    rating: HealthScoreRating
    recommendation: str
    breakdown: HealthScoreBreakdown


def rating_for_score(
    score: int,
) -> HealthScoreRating:
    if score >= 85:
        return "excellent"

    if score >= 70:
        return "good"

    if score >= 50:
        return "concerning"

    return "critical"


def calculate_run_health(
    findings: list[dict[str, Any]],
) -> HealthScoreCalculation:
    contributors: list[HealthScoreContributor] = []

    for finding in findings:
        status = FindingStatus(
            finding.get(
                "status",
                FindingStatus.OPEN.value,
            )
        )

        if status == FindingStatus.REJECTED:
            continue

        severity = Severity(finding["severity"])
        finding_type = FindingType(finding["findingType"])

        contributors.append(
            HealthScoreContributor(
                finding_id=finding["id"],
                finding_type=finding_type,
                category=finding["category"],
                severity=severity,
                deduction=(SEVERITY_DEDUCTIONS[severity]),
                explanation=(finding["explanation"]),
                suggested_wording=(finding.get("suggestedWording")),
            )
        )

    total_deduction = sum(contributor.deduction for contributor in contributors)
    score = max(
        0,
        100 - total_deduction,
    )

    breakdown = HealthScoreBreakdown(
        high_risks=sum(contributor.severity == Severity.HIGH for contributor in contributors),
        medium_risks=sum(contributor.severity == Severity.MEDIUM for contributor in contributors),
        low_risks=sum(contributor.severity == Severity.LOW for contributor in contributors),
        missing_protections=sum(
            contributor.finding_type == FindingType.MISSING_PROTECTION for contributor in contributors
        ),
        total_deduction=total_deduction,
        contributors=contributors,
    )

    return HealthScoreCalculation(
        score=score,
        rating=rating_for_score(score),
        recommendation=build_recommendation(contributors),
        breakdown=breakdown,
    )


def build_recommendation(
    contributors: list[HealthScoreContributor],
) -> str:
    if not contributors:
        return "No material contract risks are currently affecting the health score."

    ordered = sorted(
        contributors,
        key=lambda contributor: (
            SEVERITY_PRIORITY[contributor.severity],
            contributor.category.casefold(),
        ),
    )

    for contributor in ordered:
        if contributor.suggested_wording:
            return contributor.suggested_wording

    highest_priority = ordered[0]

    return (
        "Review the highest-impact "
        f"{highest_priority.category} finding "
        "and update the contract language "
        "before approval."
    )


def build_score_history(
    findings: list[dict[str, Any]],
    current_run_id: str,
    current_completed_at: datetime,
) -> list[HealthScoreHistoryPoint]:
    findings_by_run: dict[
        str,
        list[dict[str, Any]],
    ] = {}
    timestamps_by_run: dict[
        str,
        datetime,
    ] = {}

    for finding in findings:
        run_id = finding.get("runId")

        if not run_id:
            continue

        findings_by_run.setdefault(
            run_id,
            [],
        ).append(finding)

        created_at = parse_datetime(finding["createdAt"])
        previous_timestamp = timestamps_by_run.get(run_id)

        if previous_timestamp is None or created_at > previous_timestamp:
            timestamps_by_run[run_id] = created_at

    findings_by_run.setdefault(
        current_run_id,
        [],
    )
    timestamps_by_run[current_run_id] = current_completed_at

    history = []

    for run_id, run_findings in findings_by_run.items():
        calculation = calculate_run_health(run_findings)

        history.append(
            HealthScoreHistoryPoint(
                run_id=run_id,
                score=calculation.score,
                rating=calculation.rating,
                calculated_at=(timestamps_by_run[run_id]),
            )
        )

    history.sort(
        key=lambda point: point.calculated_at,
        reverse=True,
    )

    return history[:MAX_HISTORY_POINTS]


def parse_datetime(
    value: datetime | str,
) -> datetime:
    if isinstance(value, datetime):
        return value

    return datetime.fromisoformat(
        value.replace(
            "Z",
            "+00:00",
        )
    )
