import json
from typing import Any

from pydantic import ValidationError

from app.core.openai_client import get_completion
from app.data_access.approval_decisions import get_approval_decisions_for_contract
from app.data_access.contracts import get_current_version_for_contract
from app.data_access.risk_findings import get_risk_findings
from app.data_access.summary import get_summary_for_version
from app.documents.enums import FindingStatus, FindingType, Severity
from app.schemas.approval_review import (
    ApprovalChecklistItem,
    ApprovalIssue,
    ApprovalReadiness,
    ApprovalRecommendationResponse,
    ApprovalReviewInputFinding,
    ApprovalReviewResponse,
    ApprovalTimelineEvent,
)
from app.services.health_score import calculate_run_health


# Blocking: a real, decision-blocking problem - a high-severity finding
# still open, or any missing required protection regardless of severity,
# since the absence of a required protection is itself the concern.
def is_blocking(finding: dict[str, Any]) -> bool:
    severity = Severity(finding["severity"])
    finding_type = FindingType(finding["findingType"])
    return severity == Severity.HIGH or finding_type == FindingType.MISSING_PROTECTION


def build_issue_lists(
    open_findings: list[dict[str, Any]],
) -> tuple[list[ApprovalIssue], list[ApprovalIssue]]:
    blocking: list[ApprovalIssue] = []
    attention: list[ApprovalIssue] = []

    for finding in open_findings:
        issue = ApprovalIssue(
            finding_id=finding["id"],
            category=finding["category"],
            severity=Severity(finding["severity"]),
            page_number=finding.get("pageNumber"),
            evidence=finding.get("evidence"),
            finding_type=FindingType(finding["findingType"]),
        )
        if is_blocking(finding):
            blocking.append(issue)
        else:
            attention.append(issue)

    return blocking, attention

def calculate_readiness(
    has_summary: bool,
    has_clause_run: bool,
    has_risk_run: bool,
    open_findings_count: int,
    has_document: bool,
) -> ApprovalReadiness:
    # Only genuinely "reviewed" once risk analysis has actually run -
    # zero open findings before analysis has ever happened isn't the same
    # thing as everything having been looked at.
    all_findings_reviewed = has_risk_run and open_findings_count == 0

    checklist = [
        ApprovalChecklistItem(label="Summary available", complete=has_summary),
        ApprovalChecklistItem(label="Clause analysis complete", complete=has_clause_run),
        ApprovalChecklistItem(label="Risk analysis complete", complete=has_risk_run),
        ApprovalChecklistItem(label="All findings reviewed", complete=all_findings_reviewed),
        ApprovalChecklistItem(label="Evidence available", complete=has_document),
    ]

    complete_count = sum(1 for item in checklist if item.complete)
    percent = round((complete_count / len(checklist)) * 100)
    return ApprovalReadiness(percent=percent, checklist=checklist)

SYSTEM_PROMPT = """
You are a contract approval recommendation assistant.

Given a contract's health score and its currently open (unresolved) risk
findings, recommend exactly one outcome:

- ready: no open findings, or only low-severity ones with no missing
  protections. The contract is fit to move forward.
- conditional: some open findings remain (typically medium severity, or a
  single high-severity one), but nothing that should block progress
  outright - the approver should review them first.
- not_ready: multiple open high-severity findings, or any missing
  protection, or a low health score. The contract needs real work before
  it should move forward.

Write one short, plain-language explanation of the recommendation.

Requirements:

- Reference only the health score and findings actually supplied - do not
  invent any other risk, count, category, or fact.
- Never invent a confidence score or numeric percentage of your own.
- If there are no open findings at all, say so plainly and recommend
  "ready".
- Keep the explanation under 400 characters.
- Do not provide legal advice.
- Do not reveal hidden reasoning or chain of thought.

Return only valid JSON in this exact structure:

{
  "recommendation": "ready",
  "explanation": "One short plain-language explanation."
}
""".strip()


class InvalidApprovalResponseError(Exception):
    """The AI approval recommendation response is invalid."""


def build_approval_prompt(
    health_score: int | None,
    open_findings: list[ApprovalReviewInputFinding],
) -> str:
    payload = {
        "health_score": health_score,
        "open_findings": [finding.model_dump(mode="json") for finding in open_findings],
    }
    return f"Recommend an approval outcome for this contract.\n\n{json.dumps(payload)}"


def parse_approval_response(
    raw_response: str,
) -> ApprovalRecommendationResponse:
    try:
        return ApprovalRecommendationResponse.model_validate_json(raw_response)
    except ValidationError as error:
        raise InvalidApprovalResponseError from error


def generate_approval_recommendation(
    health_score: int | None,
    open_findings: list[ApprovalReviewInputFinding],
) -> ApprovalRecommendationResponse:
    if not open_findings:
        return ApprovalRecommendationResponse(
            recommendation="ready",
            explanation="No open findings remain on this contract.",
        )

    prompt = build_approval_prompt(health_score, open_findings)
    raw_response = get_completion(prompt, system_prompt=SYSTEM_PROMPT)
    return parse_approval_response(raw_response)


def build_processing_timeline(
    version: dict[str, Any],
    summary: dict[str, Any] | None,
) -> list[ApprovalTimelineEvent]:
    """A real, honest timeline built entirely from timestamps already
    stored on the version and summary documents - no fabricated or
    inferred events, only what genuinely happened and when."""
    events: list[ApprovalTimelineEvent] = []

    uploaded_at = version.get("uploadedAt")
    if uploaded_at:
        events.append(ApprovalTimelineEvent(label="Document uploaded", timestamp=uploaded_at))

    if summary is not None and summary.get("generatedAt"):
        events.append(ApprovalTimelineEvent(label="Summary generated", timestamp=summary["generatedAt"]))

    clause_completed_at = version.get("clauseExtractionCompletedAt")
    if clause_completed_at:
        events.append(
            ApprovalTimelineEvent(label="Clause analysis complete", timestamp=clause_completed_at)
        )

    risk_completed_at = version.get("riskAnalysisCompletedAt")
    if risk_completed_at:
        events.append(ApprovalTimelineEvent(label="Risk analysis complete", timestamp=risk_completed_at))

    events.sort(key=lambda event: event.timestamp)
    return events


def gather_approval_context(
    organization: str,
    requested_contract: str,
) -> ApprovalReviewResponse | None:
    """Everything needed for the Approval Review page or the Approval
    Package export - the single, real source of truth both consume, so
    the two can never show different data for the same contract."""
    version = get_current_version_for_contract(organization, requested_contract)
    if version is None:
        return None

    current_run_id = version.get("currentRiskRunId")
    has_risk_run = current_run_id is not None

    health_score: int | None = None
    recommendation: str | None = None
    explanation: str | None = None
    open_findings: list[dict[str, Any]] = []

    if has_risk_run:
        all_current_findings = get_risk_findings(
            organization,
            requested_contract,
            version["id"],
            current_run_id,
        )
        open_findings = [
            finding for finding in all_current_findings if finding["status"] == FindingStatus.OPEN.value
        ]

        health_score = calculate_run_health(all_current_findings).score

        ai_result = generate_approval_recommendation(
            health_score=health_score,
            open_findings=[
                ApprovalReviewInputFinding(
                    category=finding["category"],
                    severity=finding["severity"],
                    business_impact=finding["businessImpact"],
                    finding_type=finding["findingType"],
                )
                for finding in open_findings
            ],
        )
        recommendation = ai_result.recommendation
        explanation = ai_result.explanation

    blocking_issues, attention_issues = build_issue_lists(open_findings)

    summary = get_summary_for_version(organization, version["id"])
    has_summary = summary is not None
    has_clause_run = version.get("currentClauseRunId") is not None
    has_document = version.get("fileUrl") is not None

    readiness = calculate_readiness(
        has_summary=has_summary,
        has_clause_run=has_clause_run,
        has_risk_run=has_risk_run,
        open_findings_count=len(open_findings),
        has_document=has_document,
    )

    history = get_approval_decisions_for_contract(organization, requested_contract)
    processing_timeline = build_processing_timeline(version, summary)

    return ApprovalReviewResponse(
        recommendation=recommendation,
        explanation=explanation,
        health_score=health_score,
        readiness=readiness,
        blocking_issues=blocking_issues,
        attention_issues=attention_issues,
        history=history,
        processing_timeline=processing_timeline,
    )

