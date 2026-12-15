import json

import pytest

from app.documents.enums import BusinessImpact, FindingType, Severity
from app.schemas.approval_review import ApprovalReviewInputFinding
from app.services import approval_review as service


def a_finding(
    category: str = "Liability",
    severity: Severity = Severity.HIGH,
    business_impact: BusinessImpact = BusinessImpact.FINANCIAL,
    finding_type: FindingType = FindingType.RISKY_LANGUAGE,
) -> ApprovalReviewInputFinding:
    return ApprovalReviewInputFinding(
        category=category,
        severity=severity,
        business_impact=business_impact,
        finding_type=finding_type,
    )


def test_no_open_findings_returns_ready_without_calling_ai(monkeypatch):
    called = False

    def fake_completion(prompt, system_prompt=None):
        nonlocal called
        called = True
        return "{}"

    monkeypatch.setattr(service, "get_completion", fake_completion)

    result = service.generate_approval_recommendation(health_score=100, open_findings=[])

    assert called is False
    assert result.recommendation == "ready"
    assert "no open findings" in result.explanation.lower()


def test_generates_recommendation_from_ai_response(monkeypatch):
    captured = {}

    def fake_completion(prompt, system_prompt=None):
        captured["prompt"] = prompt
        captured["system_prompt"] = system_prompt
        return json.dumps(
            {
                "recommendation": "not_ready",
                "explanation": "2 high-severity findings remain open in Liability and Indemnification.",
            }
        )

    monkeypatch.setattr(service, "get_completion", fake_completion)

    findings = [
        a_finding(category="Liability", severity=Severity.HIGH),
        a_finding(category="Indemnification", severity=Severity.HIGH),
    ]

    result = service.generate_approval_recommendation(health_score=45, open_findings=findings)

    assert result.recommendation == "not_ready"
    assert "Liability" in result.explanation

    payload = json.loads(captured["prompt"].split("\n\n", 1)[1])
    assert payload["health_score"] == 45
    assert len(payload["open_findings"]) == 2
    assert payload["open_findings"][0]["category"] == "Liability"


def test_invalid_json_raises_error(monkeypatch):
    monkeypatch.setattr(service, "get_completion", lambda prompt, system_prompt=None: "not json")

    with pytest.raises(service.InvalidApprovalResponseError):
        service.generate_approval_recommendation(health_score=80, open_findings=[a_finding()])


def test_missing_required_field_raises_error(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: json.dumps({"recommendation": "ready"}),
    )

    with pytest.raises(service.InvalidApprovalResponseError):
        service.generate_approval_recommendation(health_score=80, open_findings=[a_finding()])


def test_invalid_recommendation_value_raises_error(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: json.dumps(
            {"recommendation": "maybe", "explanation": "Unclear."}
        ),
    )

    with pytest.raises(service.InvalidApprovalResponseError):
        service.generate_approval_recommendation(health_score=80, open_findings=[a_finding()])


def a_stored_finding(
    finding_id: str = "finding-1",
    category: str = "Liability",
    severity: str = "high",
    finding_type: str = "risky_language",
    page_number: int | None = None,
    evidence: str | None = None,
    status: str = "open",
    business_impact: str = "financial",
) -> dict:
    return {
        "id": finding_id,
        "category": category,
        "severity": severity,
        "findingType": finding_type,
        "pageNumber": page_number,
        "evidence": evidence,
        "status": status,
        "explanation": "This is why it matters.",
        "businessImpact": business_impact,
    }


def test_high_severity_finding_is_blocking():
    finding = a_stored_finding(severity="high", finding_type="risky_language")
    assert service.is_blocking(finding) is True


def test_missing_protection_is_blocking_regardless_of_severity():
    finding = a_stored_finding(severity="low", finding_type="missing_protection")
    assert service.is_blocking(finding) is True


def test_medium_risky_language_is_not_blocking():
    finding = a_stored_finding(severity="medium", finding_type="risky_language")
    assert service.is_blocking(finding) is False


def test_build_issue_lists_splits_blocking_from_attention():
    findings = [
        a_stored_finding("f1", "Liability", "high", "risky_language"),
        a_stored_finding("f2", "Governing Law", "medium", "missing_clause"),
        a_stored_finding("f3", "Indemnification", "low", "missing_protection"),
    ]

    blocking, attention = service.build_issue_lists(findings)

    assert [issue.finding_id for issue in blocking] == ["f1", "f3"]
    assert [issue.finding_id for issue in attention] == ["f2"]


def test_build_issue_lists_carries_page_number_through():
    findings = [a_stored_finding("f1", "Liability", "high", "risky_language", page_number=5)]

    blocking, _ = service.build_issue_lists(findings)

    assert blocking[0].page_number == 5
   

   
def test_build_issue_lists_carries_evidence_through():
    findings = [
        a_stored_finding(
            "f1", "Liability", "high", "risky_language", evidence="The Company shall be liable."
        )
    ]

    blocking, _ = service.build_issue_lists(findings)

    assert blocking[0].evidence == "The Company shall be liable."


def test_readiness_is_100_when_everything_is_complete():
    readiness = service.calculate_readiness(
        has_summary=True,
        has_clause_run=True,
        has_risk_run=True,
        open_findings_count=0,
        has_document=True,
    )
    assert readiness.percent == 100
    assert all(item.complete for item in readiness.checklist)


def test_readiness_reflects_partial_completion():
    readiness = service.calculate_readiness(
        has_summary=True,
        has_clause_run=False,
        has_risk_run=True,
        open_findings_count=2,
        has_document=True,
    )
    # 3 of 5 items complete
    assert readiness.percent == 60
    labels_complete = {item.label: item.complete for item in readiness.checklist}
    assert labels_complete["Clause analysis complete"] is False
    assert labels_complete["All findings reviewed"] is False


def test_zero_open_findings_before_risk_analysis_is_not_reviewed():
    # Zero open findings only means something once risk analysis has
    # actually run - not before, when there's simply nothing there yet.
    readiness = service.calculate_readiness(
        has_summary=True,
        has_clause_run=True,
        has_risk_run=False,
        open_findings_count=0,
        has_document=True,
    )
    labels_complete = {item.label: item.complete for item in readiness.checklist}
    assert labels_complete["All findings reviewed"] is False


def test_processing_timeline_includes_only_real_completed_stages():
    version = {
        "uploadedAt": "2026-09-01T09:00:00+00:00",
        "clauseExtractionCompletedAt": "2026-09-01T09:05:00+00:00",
        "riskAnalysisCompletedAt": None,
    }
    timeline = service.build_processing_timeline(version, summary=None)

    labels = [event.label for event in timeline]
    assert labels == ["Document uploaded", "Clause analysis complete"]


def test_processing_timeline_includes_summary_when_present():
    version = {
        "uploadedAt": "2026-09-01T09:00:00+00:00",
        "clauseExtractionCompletedAt": None,
        "riskAnalysisCompletedAt": None,
    }
    summary = {"generatedAt": "2026-09-01T09:02:00+00:00"}

    timeline = service.build_processing_timeline(version, summary)

    labels = [event.label for event in timeline]
    assert labels == ["Document uploaded", "Summary generated"]


def test_processing_timeline_is_sorted_chronologically():
    version = {
        "uploadedAt": "2026-09-01T09:00:00+00:00",
        "clauseExtractionCompletedAt": "2026-09-01T09:10:00+00:00",
        "riskAnalysisCompletedAt": "2026-09-01T09:05:00+00:00",
    }
    timeline = service.build_processing_timeline(version, summary=None)

    labels = [event.label for event in timeline]
    assert labels == ["Document uploaded", "Risk analysis complete", "Clause analysis complete"]


def test_gather_approval_context_returns_none_for_unknown_contract(monkeypatch):
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: None)

    result = service.gather_approval_context("org-1", "contract-1")

    assert result is None


def test_gather_approval_context_orchestrates_a_full_review(monkeypatch):
    version = {
        "id": "version-1",
        "currentRiskRunId": "run-1",
        "currentClauseRunId": "clause-run-1",
        "fileUrl": "/api/files/some/path.pdf",
        "uploadedAt": "2026-09-01T09:00:00+00:00",
    }
    findings = [a_stored_finding("f1", "Liability", "high", "risky_language")]

    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_risk_findings", lambda *args: findings)
    monkeypatch.setattr(service, "get_summary_for_version", lambda org, vid: None)
    monkeypatch.setattr(service, "get_approval_decisions_for_contract", lambda org, cid: [])
    monkeypatch.setattr(
        service,
        "get_completion",
        lambda prompt, system_prompt=None: json.dumps(
            {"recommendation": "not_ready", "explanation": "1 high-severity Liability finding remains open."}
        ),
    )

    result = service.gather_approval_context("org-1", "contract-1")

    assert result is not None
    assert result.recommendation == "not_ready"
    assert result.explanation == "1 high-severity Liability finding remains open."
    assert len(result.blocking_issues) == 1
    assert result.blocking_issues[0].finding_id == "f1"
    assert result.processing_timeline[0].label == "Document uploaded"

