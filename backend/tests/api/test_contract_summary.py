from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.shapes import SummaryDocument
from app.main import app

CONTRACT_ID = "11111111-1111-1111-1111-111111111111"
VERSION_ID = "version-1"

STORED_SUMMARY = {
    "id": f"{VERSION_ID}-summary",
    "summaryText": "This is an NDA between Acme and Beta.",
    "generatedAt": "2024-01-01T00:00:00+00:00",
    "fields": [
        {"key": "parties", "value": "Acme Inc.; Beta LLC", "pageNumber": 1},
        {"key": "effective_date", "value": "January 1, 2024", "pageNumber": 1},
        {"key": "termination_date", "value": None, "pageNumber": None},
        {"key": "governing_law", "value": "State of Delaware", "pageNumber": 4},
    ],
}


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def stub_lookups(monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: {"id": cid})
    monkeypatch.setattr(
        routes,
        "get_current_version_for_contract",
        lambda org, cid: {
            "id": VERSION_ID,
            "versionNumber": 2,
            "processingStatus": "done",
        },
    )
    monkeypatch.setattr(routes, "get_pages_for_version", lambda org, vid: [{"pageNumber": 1, "text": "x"}])
    yield


def get_summary(client):
    return client.get(f"/api/contracts/{CONTRACT_ID}/summary")


def post_summary(client):
    return client.post(f"/api/contracts/{CONTRACT_ID}/summary")


class TestGetSummary:
    def test_404_when_the_contract_does_not_exist(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

        assert get_summary(client).status_code == 404

    def test_404_when_no_summary_has_been_generated_yet(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_summary_for_version", lambda org, vid: None)

        assert get_summary(client).status_code == 404

    def test_returns_the_stored_summary(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_summary_for_version", lambda org, vid: STORED_SUMMARY)

        response = get_summary(client)

        assert response.status_code == 200
        body = response.json()
        assert body["version_number"] == 2
        assert body["summary_text"] == "This is an NDA between Acme and Beta."
        assert len(body["fields"]) == 4

    def test_a_missing_field_is_reported_with_a_null_value_not_dropped(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_summary_for_version", lambda org, vid: STORED_SUMMARY)

        response = get_summary(client)

        body = response.json()
        by_key = {f["key"]: f for f in body["fields"]}
        assert by_key["termination_date"]["value"] is None
        assert by_key["termination_date"]["page_number"] is None

    def test_a_present_field_carries_its_source_page(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_summary_for_version", lambda org, vid: STORED_SUMMARY)

        response = get_summary(client)

        body = response.json()
        by_key = {f["key"]: f for f in body["fields"]}
        assert by_key["governing_law"]["value"] == "State of Delaware"
        assert by_key["governing_law"]["page_number"] == 4


class TestPostSummary:
    def test_404_when_the_contract_does_not_exist(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

        assert post_summary(client).status_code == 404

    def test_409_when_the_version_has_not_finished_processing(self, client, monkeypatch):
        monkeypatch.setattr(
            routes,
            "get_current_version_for_contract",
            lambda org, cid: {
                "id": VERSION_ID,
                "versionNumber": 2,
                "processingStatus": "extracting",
            },
        )

        assert post_summary(client).status_code == 409

    def test_502_when_generation_fails(self, client, monkeypatch):
        monkeypatch.setattr(
            routes,
            "generate_and_save_summary",
            lambda org, contract_id, version_id, pages: None,
        )

        assert post_summary(client).status_code == 502

    def test_returns_the_freshly_generated_summary(self, client, monkeypatch):
        document = SummaryDocument(
            id=f"{VERSION_ID}-summary",
            organization_id="org-1",
            version_id=VERSION_ID,
            contract_id=CONTRACT_ID,
            summary_text="A freshly generated summary.",
            fields=[],
            generated_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        monkeypatch.setattr(
            routes,
            "generate_and_save_summary",
            lambda org, contract_id, version_id, pages: document,
        )

        response = post_summary(client)

        assert response.status_code == 200
        body = response.json()
        assert body["summary_text"] == "A freshly generated summary."
        assert body["version_number"] == 2

    def test_passes_the_current_version_pages_to_the_service(self, client, monkeypatch):
        captured = {}

        def fake_generate(org, contract_id, version_id, pages):
            captured["org"] = org
            captured["contract_id"] = contract_id
            captured["version_id"] = version_id
            captured["pages"] = pages
            return SummaryDocument(
                id=f"{version_id}-summary",
                organization_id=org,
                version_id=version_id,
                contract_id=contract_id,
                summary_text="x",
                fields=[],
            )

        monkeypatch.setattr(routes, "generate_and_save_summary", fake_generate)

        post_summary(client)

        assert captured["version_id"] == VERSION_ID
        assert captured["contract_id"] == CONTRACT_ID
        assert captured["pages"] == [{"pageNumber": 1, "text": "x"}]
