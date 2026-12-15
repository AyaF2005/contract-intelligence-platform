from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.approval_review as routes
from app.api.deps import get_current_user
from app.core.dependencies import current_organization_id
from app.schemas.approval_review import ApprovalChecklistItem, ApprovalReadiness, ApprovalReviewResponse

ORG = "00000000-0000-0000-0000-000000000001"
RUN_ID = "risk-run-1"
USER_ID = "user-1"


@pytest.fixture
def client():
    test_app = FastAPI()

    test_app.include_router(
        routes.router,
        prefix="/api/contracts",
        tags=["Approval Review"],
    )

    test_app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)
    test_app.dependency_overrides[get_current_user] = lambda: {
        "id": USER_ID,
        "organizationId": ORG,
    }

    yield TestClient(test_app)

    test_app.dependency_overrides.clear()


def a_version(**overrides) -> dict:
    base = {
        "id": "version-1",
        "currentRiskRunId": RUN_ID,
        "currentClauseRunId": "clause-run-1",
        "fileUrl": "/api/files/some/path.pdf",
        "uploadedAt": "2026-09-01T09:00:00+00:00",
    }
    base.update(overrides)
    return base


def a_finding(**overrides) -> dict:
    base = {
        "id": "finding-1",
        "category": "Liability",
        "severity": "high",
        "businessImpact": "financial",
        "findingType": "risky_language",
        "explanation": "This is why it matters.",
        "status": "open",
    }
    base.update(overrides)
    return base


def test_returns_404_for_unknown_contract(client, monkeypatch):
    monkeypatch.setattr(routes, "gather_approval_context", lambda org, cid: None)

    response = client.get(f"/api/contracts/{uuid4()}/approval-review")

    assert response.status_code == 404
    assert response.json() == {"detail": "Contract not found"}


def test_returns_the_gathered_context(client, monkeypatch):
    fake_context = ApprovalReviewResponse(
        recommendation="ready",
        explanation="No open findings remain on this contract.",
        health_score=100,
        readiness=ApprovalReadiness(
            percent=100,
            checklist=[ApprovalChecklistItem(label="Summary available", complete=True)],
        ),
        blocking_issues=[],
        attention_issues=[],
        history=[],
        processing_timeline=[],
    )
    monkeypatch.setattr(routes, "gather_approval_context", lambda org, cid: fake_context)

    response = client.get(f"/api/contracts/{uuid4()}/approval-review")

    assert response.status_code == 200
    payload = response.json()
    assert payload["recommendation"] == "ready"
    assert payload["health_score"] == 100
    assert payload["readiness"]["percent"] == 100


def test_package_returns_404_for_unknown_contract(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

    response = client.get(f"/api/contracts/{uuid4()}/approval-review/package")

    assert response.status_code == 404


def test_package_returns_a_real_pdf(client, monkeypatch):
    fake_context = ApprovalReviewResponse(
        recommendation="ready",
        explanation="No open findings remain on this contract.",
        health_score=100,
        readiness=ApprovalReadiness(percent=100, checklist=[]),
        blocking_issues=[],
        attention_issues=[],
        history=[],
        processing_timeline=[],
    )
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: {"name": "Test Contract"})
    monkeypatch.setattr(routes, "gather_approval_context", lambda org, cid: fake_context)
    monkeypatch.setattr(routes, "generate_approval_package_pdf", lambda name, ctx: b"%PDF-fake-bytes")

    response = client.get(f"/api/contracts/{uuid4()}/approval-review/package")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert response.content == b"%PDF-fake-bytes"


def test_decision_endpoint_returns_404_for_unknown_contract(client, monkeypatch):
    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, cid: None)

    response = client.post(
        f"/api/contracts/{uuid4()}/approval-review/decision",
        json={"decision": "approve", "reason": "Looks good."},
    )

    assert response.status_code == 404


def test_decision_endpoint_records_and_returns_the_decision(client, monkeypatch):
    captured = {}

    def fake_record(**kwargs):
        captured.update(kwargs)
        return {
            "decision": kwargs["decision"].value,
            "reason": kwargs["reason"],
            "decidedBy": kwargs["decided_by"],
            "decidedAt": "2026-09-04T10:00:00+00:00",
        }

    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, cid: a_version())
    monkeypatch.setattr(routes, "record_approval_decision", fake_record)

    response = client.post(
        f"/api/contracts/{uuid4()}/approval-review/decision",
        json={"decision": "reject", "reason": "Missing indemnification protection."},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["decision"] == "reject"
    assert payload["reason"] == "Missing indemnification protection."
    assert payload["decided_by"] == USER_ID
    assert captured["decided_by"] == USER_ID


def test_decision_endpoint_requires_a_reason(client, monkeypatch):
    monkeypatch.setattr(routes, "get_current_version_for_contract", lambda org, cid: a_version())

    response = client.post(
        f"/api/contracts/{uuid4()}/approval-review/decision",
        json={"decision": "approve", "reason": ""},
    )

    assert response.status_code == 422
    