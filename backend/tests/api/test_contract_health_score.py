from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.health_scores as routes
from app.core.dependencies import (
    current_organization_id,
)

ORG = "00000000-0000-0000-0000-000000000001"
RUN_ID = "risk-run-1"
COMPLETED_AT = "2026-09-02T12:00:00+00:00"


@pytest.fixture
def client():
    test_app = FastAPI()

    test_app.include_router(
        routes.router,
        prefix="/api/contracts",
        tags=["Health Score"],
    )

    test_app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)

    yield TestClient(test_app)

    test_app.dependency_overrides.clear()


def a_finding(
    contract_id: str,
) -> dict:
    return {
        "id": "finding-1",
        "type": "risk_finding",
        "organizationId": ORG,
        "contractId": contract_id,
        "versionId": "version-1",
        "runId": RUN_ID,
        "findingOrder": 0,
        "findingType": "risky_language",
        "severity": "high",
        "category": "Termination Rights",
        "explanation": ("Immediate termination creates material contractual risk."),
        "suggestedWording": ("Require 30 days' written notice before termination."),
        "status": "open",
        "createdAt": COMPLETED_AT,
    }


def test_returns_current_health_score(
    client,
    monkeypatch,
):
    contract_id = str(uuid4())
    findings = [a_finding(contract_id)]

    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, requested_id: {
            "id": "version-1",
            "currentRiskRunId": RUN_ID,
            "riskAnalysisCompletedAt": (COMPLETED_AT),
        },
    )
    monkeypatch.setattr(
        routes,
        "get_risk_findings",
        lambda organization_id, requested_contract_id, version_id, run_id: findings,
    )
    monkeypatch.setattr(
        routes,
        "get_all_risk_findings_for_version",
        lambda organization_id, requested_contract_id, version_id: findings,
    )

    response = client.get((f"/api/contracts/{contract_id}/health-score"))

    assert response.status_code == 200

    payload = response.json()

    assert payload["contract_id"] == (contract_id)
    assert payload["version_id"] == ("version-1")
    assert payload["score"] == 75
    assert payload["rating"] == "good"
    assert payload["recommendation"] == ("Require 30 days' written notice before termination.")
    assert payload["breakdown"]["high_risks"] == 1
    assert payload["breakdown"]["total_deduction"] == 25
    assert payload["history"][0]["run_id"] == RUN_ID


def test_returns_404_for_unknown_contract(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: None,
    )

    response = client.get((f"/api/contracts/{uuid4()}/health-score"))

    assert response.status_code == 404
    assert response.json() == {"detail": "Contract not found"}


def test_returns_409_before_risk_analysis(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: {
            "id": "version-1",
            "currentRiskRunId": None,
            "riskAnalysisCompletedAt": None,
        },
    )

    response = client.get((f"/api/contracts/{uuid4()}/health-score"))

    assert response.status_code == 409
    assert response.json() == {"detail": ("Health score is not available yet")}


def test_empty_completed_run_scores_100(
    client,
    monkeypatch,
):
    contract_id = str(uuid4())

    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, requested_id: {
            "id": "version-1",
            "currentRiskRunId": "empty-run",
            "riskAnalysisCompletedAt": (COMPLETED_AT),
        },
    )
    monkeypatch.setattr(
        routes,
        "get_risk_findings",
        lambda *args: [],
    )
    monkeypatch.setattr(
        routes,
        "get_all_risk_findings_for_version",
        lambda *args: [],
    )

    response = client.get((f"/api/contracts/{contract_id}/health-score"))

    assert response.status_code == 200
    assert response.json()["score"] == 100
    assert response.json()["rating"] == "excellent"
    assert response.json()["history"][0]["run_id"] == "empty-run"
