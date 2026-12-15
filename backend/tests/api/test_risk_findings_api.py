from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.finding_reviews as routes
from app.api.deps import get_current_user
from app.core.dependencies import (
    current_organization_id,
)
from app.main import app as public_app

ORG = "00000000-0000-0000-0000-000000000001"
USER_ID = "user-1"
RUN_ID = "risk-run-1"


def stored_finding(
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
        "businessImpact": "operational",
        "category": "Termination Rights",
        "evidence": ("The Company may terminate immediately."),
        "chunkId": "chunk-1",
        "pageNumber": 1,
        "protectionId": None,
        "explanation": ("The provision allows immediate termination without notice."),
        "suggestedWording": ("The Company may terminate with 30 days' written notice."),
        "status": "open",
        "replacementWording": None,
        "decisions": [],
        "createdAt": ("2026-09-01T10:00:00Z"),
    }


@pytest.fixture
def client():
    test_app = FastAPI()

    test_app.include_router(
        routes.router,
        prefix="/api/contracts",
        tags=["Risk Findings"],
    )

    test_app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)

    test_app.dependency_overrides[get_current_user] = lambda: {
        "id": USER_ID,
        "organizationId": ORG,
    }

    yield TestClient(test_app)

    test_app.dependency_overrides.clear()


def test_risk_routes_are_not_registered_publicly():
    client = TestClient(public_app)
    contract_id = uuid4()

    list_response = client.get(f"/api/contracts/{contract_id}/risks")
    decision_response = client.patch(
        (f"/api/contracts/{contract_id}/risks/finding-1/decision"),
        json={"decision": "accept"},
    )

    assert list_response.status_code == 404
    assert decision_response.status_code == 404


def test_lists_current_analysis_run_findings(
    client,
    monkeypatch,
):
    contract_id = str(uuid4())
    captured = {}

    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, requested_id: {
            "id": "version-1",
            "currentRiskRunId": RUN_ID,
        },
    )

    def fake_get_findings(
        organization_id,
        requested_contract_id,
        version_id,
        run_id,
    ):
        captured.update(
            {
                "organization_id": (organization_id),
                "contract_id": (requested_contract_id),
                "version_id": version_id,
                "run_id": run_id,
            }
        )

        return [stored_finding(contract_id)]

    monkeypatch.setattr(
        routes,
        "get_risk_findings",
        fake_get_findings,
    )

    response = client.get(f"/api/contracts/{contract_id}/risks")

    assert response.status_code == 200

    payload = response.json()

    assert len(payload["findings"]) == 1
    assert payload["findings"][0]["id"] == "finding-1"
    assert payload["findings"][0]["finding_type"] == "risky_language"
    assert payload["findings"][0]["status"] == "open"
    assert captured == {
        "organization_id": ORG,
        "contract_id": contract_id,
        "version_id": "version-1",
        "run_id": RUN_ID,
    }


def test_returns_empty_before_completed_analysis(
    client,
    monkeypatch,
):
    contract_id = str(uuid4())

    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, requested_id: {
            "id": "version-1",
            "currentRiskRunId": None,
        },
    )

    def unexpected_query(*args, **kwargs):
        raise AssertionError("No findings should be queried")

    monkeypatch.setattr(
        routes,
        "get_risk_findings",
        unexpected_query,
    )

    response = client.get(f"/api/contracts/{contract_id}/risks")

    assert response.status_code == 200
    assert response.json() == {"findings": []}


def test_returns_404_when_contract_has_no_version(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: None,
    )

    response = client.get(f"/api/contracts/{uuid4()}/risks")

    assert response.status_code == 404
    assert response.json() == {"detail": "Contract not found"}


def test_records_finding_decision(
    client,
    monkeypatch,
):
    contract_id = str(uuid4())
    captured = {}

    def fake_apply(
        organization_id,
        contract_id,
        finding_id,
        user_id,
        request,
    ):
        captured.update(
            {
                "organization_id": (organization_id),
                "contract_id": contract_id,
                "finding_id": finding_id,
                "user_id": user_id,
                "request": request,
            }
        )

        finding = stored_finding(contract_id)
        finding["status"] = "overridden"
        finding["replacementWording"] = "Either party may terminate with 60 days' written notice."
        finding["decisions"] = [
            {
                "decision": "override",
                "decidedBy": USER_ID,
                "decidedAt": ("2026-09-01T10:30:00Z"),
                "replacementWording": ("Either party may terminate with 60 days' written notice."),
            }
        ]

        return finding

    monkeypatch.setattr(
        routes,
        "apply_finding_decision",
        fake_apply,
    )

    response = client.patch(
        (f"/api/contracts/{contract_id}/risks/finding-1/decision"),
        json={
            "decision": "override",
            "replacement_wording": ("Either party may terminate with 60 days' written notice."),
        },
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["status"] == "overridden"
    assert payload["replacement_wording"] == ("Either party may terminate with 60 days' written notice.")
    assert payload["decisions"][0]["decided_by"] == USER_ID
    assert captured["organization_id"] == ORG
    assert captured["contract_id"] == contract_id
    assert captured["finding_id"] == "finding-1"
    assert captured["user_id"] == USER_ID


def test_returns_404_for_unknown_finding(
    client,
    monkeypatch,
):
    def fake_apply(
        organization_id,
        contract_id,
        finding_id,
        user_id,
        request,
    ):
        raise (routes.RiskFindingNotFoundError)

    monkeypatch.setattr(
        routes,
        "apply_finding_decision",
        fake_apply,
    )

    response = client.patch(
        (f"/api/contracts/{uuid4()}/risks/missing-finding/decision"),
        json={"decision": "accept"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Risk finding not found"}
