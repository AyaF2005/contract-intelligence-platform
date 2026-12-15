import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.api.deps import get_current_user
from app.documents.shapes import SummaryDocument, SummaryFieldValue
from app.main import app
from app.services.summary import SummaryNotFoundError

CONTRACT_ID = "11111111-1111-1111-1111-111111111111"
VERSION_ID = "version-1"
ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def user():
    return {"id": "editor-1", "fullName": "Jamie Editor", "email": "jamie@demo.local"}


@pytest.fixture
def client(user):
    app.dependency_overrides[get_current_user] = lambda: user
    yield TestClient(app)
    app.dependency_overrides.clear()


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
    monkeypatch.setattr(routes, "get_user_by_id", lambda org, uid: None)
    yield


def patch_field(client, field_key, value):
    return client.patch(
        f"/api/contracts/{CONTRACT_ID}/summary/fields/{field_key}",
        json={"value": value},
    )


def get_history(client, field_key):
    return client.get(f"/api/contracts/{CONTRACT_ID}/summary/fields/{field_key}/history")


class TestUpdateSummaryField:
    def test_404_when_the_contract_does_not_exist(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

        assert patch_field(client, "governing_law", "Texas").status_code == 404

    def test_404_when_no_summary_exists_yet(self, client, monkeypatch):
        def raise_not_found(*args, **kwargs):
            raise SummaryNotFoundError(VERSION_ID)

        monkeypatch.setattr(routes, "edit_summary_field", raise_not_found)

        assert patch_field(client, "governing_law", "Texas").status_code == 404

    def test_422_for_a_field_key_outside_the_fixed_set(self, client):
        assert patch_field(client, "not_a_real_field", "x").status_code == 422

    def test_returns_the_updated_field(self, client, monkeypatch):
        document = SummaryDocument(
            id=f"{VERSION_ID}-summary",
            organization_id=ORG,
            version_id=VERSION_ID,
            contract_id=CONTRACT_ID,
            summary_text="x",
            fields=[
                SummaryFieldValue(
                    key="governing_law",
                    value="State of Texas",
                    page_number=4,
                    edited_by="editor-1",
                )
            ],
        )
        monkeypatch.setattr(
            routes,
            "edit_summary_field",
            lambda org, cid, vid, key, value, edited_by: document,
        )

        response = patch_field(client, "governing_law", "State of Texas")

        assert response.status_code == 200
        body = response.json()
        assert body["key"] == "governing_law"
        assert body["value"] == "State of Texas"
        assert body["edited_by"] == "editor-1"  # falls back to id, lookup returns None here

    def test_passes_the_current_user_as_the_editor(self, client, monkeypatch):
        captured = {}

        def fake_edit(org, contract_id, version_id, field_key, value, edited_by):
            captured["edited_by"] = edited_by
            return SummaryDocument(
                id=f"{version_id}-summary",
                organization_id=org,
                version_id=version_id,
                contract_id=contract_id,
                summary_text="x",
                fields=[SummaryFieldValue(key=field_key, value=value)],
            )

        monkeypatch.setattr(routes, "edit_summary_field", fake_edit)

        patch_field(client, "parties", "Acme Inc.")

        assert captured["edited_by"] == "editor-1"

    def test_a_blank_value_is_passed_through_for_the_service_to_clear(self, client, monkeypatch):
        captured = {}

        def fake_edit(org, contract_id, version_id, field_key, value, edited_by):
            captured["value"] = value
            return SummaryDocument(
                id=f"{version_id}-summary",
                organization_id=org,
                version_id=version_id,
                contract_id=contract_id,
                summary_text="x",
                fields=[SummaryFieldValue(key=field_key, value=None)],
            )

        monkeypatch.setattr(routes, "edit_summary_field", fake_edit)

        patch_field(client, "parties", "   ")

        assert captured["value"] == "   "


class TestSummaryFieldHistory:
    def test_404_when_the_contract_does_not_exist(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_contract_by_id", lambda org, cid: None)

        assert get_history(client, "governing_law").status_code == 404

    def test_returns_an_empty_list_when_the_field_was_never_edited(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_field_edit_history", lambda org, vid, key: [])

        response = get_history(client, "governing_law")

        assert response.status_code == 200
        assert response.json()["edits"] == []

    def test_returns_every_edit_with_before_and_after(self, client, monkeypatch):
        monkeypatch.setattr(
            routes,
            "get_field_edit_history",
            lambda org, vid, key: [
                {
                    "previousValue": None,
                    "newValue": "Delaware",
                    "editedBy": "editor-1",
                    "editedAt": "2024-01-01T00:00:00+00:00",
                },
                {
                    "previousValue": "Delaware",
                    "newValue": "Texas",
                    "editedBy": "editor-1",
                    "editedAt": "2024-01-02T00:00:00+00:00",
                },
            ],
        )

        response = get_history(client, "governing_law")

        body = response.json()
        assert body["field_key"] == "governing_law"
        assert len(body["edits"]) == 2
        assert body["edits"][0]["previous_value"] is None
        assert body["edits"][0]["new_value"] == "Delaware"
        assert body["edits"][1]["previous_value"] == "Delaware"
        assert body["edits"][1]["new_value"] == "Texas"

    def test_resolves_the_editor_name_when_the_user_is_found(self, client, monkeypatch):
        monkeypatch.setattr(routes, "get_user_by_id", lambda org, uid: {"fullName": "Jamie Editor"})
        monkeypatch.setattr(
            routes,
            "get_field_edit_history",
            lambda org, vid, key: [
                {
                    "previousValue": None,
                    "newValue": "Delaware",
                    "editedBy": "editor-1",
                    "editedAt": "2024-01-01T00:00:00+00:00",
                },
            ],
        )

        response = get_history(client, "governing_law")

        assert response.json()["edits"][0]["edited_by"] == "Jamie Editor"
