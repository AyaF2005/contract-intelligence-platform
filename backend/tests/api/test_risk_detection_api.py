from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.routes.risks as routes
from app.core.dependencies import current_organization_id
from app.documents.enums import FindingType
from app.main import app as public_app
from app.schemas.risks import (
    RiskIdentificationFinding,
    RiskIdentificationResponse,
)

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def client():
    test_app = FastAPI()
    test_app.include_router(
        routes.router,
        prefix="/api/contracts",
        tags=["Risks"],
    )
    test_app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)

    yield TestClient(test_app)

    test_app.dependency_overrides.clear()


def test_risk_endpoint_is_not_registered_publicly():
    client = TestClient(public_app)

    response = client.post(f"/api/contracts/{uuid4()}/risks/analyze")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_identifies_contract_risks(
    client,
    monkeypatch,
):
    contract_id = uuid4()
    captured = {}

    def fake_identify(
        organization_id,
        requested_contract_id,
    ):
        captured["organization_id"] = organization_id
        captured["contract_id"] = requested_contract_id
        return RiskIdentificationResponse(
            findings=[
                RiskIdentificationFinding(
                    finding_type=(FindingType.RISKY_LANGUAGE),
                    category="Liability",
                    evidence=("The supplier shall have unlimited liability."),
                    chunk_id="chunk-1",
                    page_number=2,
                )
            ]
        )

    monkeypatch.setattr(
        routes,
        "identify_contract_risks",
        fake_identify,
    )

    response = client.post(f"/api/contracts/{contract_id}/risks/analyze")

    assert response.status_code == 200
    assert response.json() == {
        "findings": [
            {
                "finding_type": "risky_language",
                "category": "Liability",
                "evidence": ("The supplier shall have unlimited liability."),
                "chunk_id": "chunk-1",
                "page_number": 2,
            }
        ]
    }
    assert captured["organization_id"] == ORG
    assert captured["contract_id"] == str(contract_id)


def test_returns_404_when_contract_is_missing(
    client,
    monkeypatch,
):
    def fake_identify(
        organization_id,
        contract_id,
    ):
        raise routes.ContractNotFoundError

    monkeypatch.setattr(
        routes,
        "identify_contract_risks",
        fake_identify,
    )

    response = client.post(f"/api/contracts/{uuid4()}/risks/analyze")

    assert response.status_code == 404
    assert response.json() == {"detail": "Contract not found"}


def test_returns_409_when_contract_is_not_ready(
    client,
    monkeypatch,
):
    def fake_identify(
        organization_id,
        contract_id,
    ):
        raise routes.ContractNotReadyError

    monkeypatch.setattr(
        routes,
        "identify_contract_risks",
        fake_identify,
    )

    response = client.post(f"/api/contracts/{uuid4()}/risks/analyze")

    assert response.status_code == 409
    assert response.json() == {"detail": ("Contract is not ready for risk analysis")}


def test_returns_502_for_invalid_ai_response(
    client,
    monkeypatch,
):
    def fake_identify(
        organization_id,
        contract_id,
    ):
        raise routes.InvalidRiskResponseError

    monkeypatch.setattr(
        routes,
        "identify_contract_risks",
        fake_identify,
    )

    response = client.post(f"/api/contracts/{uuid4()}/risks/analyze")

    assert response.status_code == 502
    assert response.json() == {"detail": ("Risk analysis returned an invalid response")}
