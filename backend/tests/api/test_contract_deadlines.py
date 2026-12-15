from uuid import UUID

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.core.dependencies import current_organization_id
from app.main import app

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def client():
    app.dependency_overrides[current_organization_id] = lambda: UUID(ORG)
    yield TestClient(app)
    app.dependency_overrides.pop(current_organization_id, None)


def test_returns_deadlines_for_the_organization(client, monkeypatch):
    def fake_deadlines(organization_id):
        assert organization_id == ORG
        return [
            {
                "contract_id": "contract-1",
                "contract_name": "Example NDA",
                "date_type": "end",
                "value": "September 1, 2026",
                "date": "2026-09-01T00:00:00",
                "derived": False,
                "needs_review": False,
                "days_remaining": 3,
                "page_number": 2,
                "urgency": "due_this_week",
                "reminder_flag": True,
            }
        ]

    monkeypatch.setattr(routes, "get_upcoming_deadlines", fake_deadlines)

    response = client.get("/api/contracts/deadlines")

    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "contractId": "contract-1",
            "contractName": "Example NDA",
            "dateType": "end",
            "value": "September 1, 2026",
            "date": "2026-09-01T00:00:00",
            "derived": False,
            "needsReview": False,
            "daysRemaining": 3,
            "pageNumber": 2,
            "urgency": "due_this_week",
            "reminderFlag": True,
        }
    ]

def test_returns_empty_list_when_there_are_no_deadlines(client, monkeypatch):
    monkeypatch.setattr(routes, "get_upcoming_deadlines", lambda organization_id: [])

    response = client.get("/api/contracts/deadlines")

    assert response.status_code == 200
    assert response.json()["items"] == []