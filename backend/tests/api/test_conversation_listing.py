from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.shapes import ConversationDocument
from app.main import app

ORG = "00000000-0000-0000-0000-000000000001"
WHEN = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def client():
    return TestClient(app)


def a_conversation(conversation_id="conv-1", contract_id="contract-1"):
    return ConversationDocument(
        id=conversation_id,
        organization_id=ORG,
        contract_id=contract_id,
        created_at=WHEN,
        updated_at=WHEN,
    )


@pytest.fixture
def listing(monkeypatch):
    """The list endpoint with its three lookups stubbed."""

    def setup(conversations=(), total=None, titles=None, names=None):
        conversations = list(conversations)
        monkeypatch.setattr(
            routes,
            "get_conversations_page",
            lambda org, offset, page_size: (
                conversations,
                len(conversations) if total is None else total,
            ),
        )
        monkeypatch.setattr(
            routes, "get_opening_questions", lambda org, ids: dict(titles or {})
        )
        monkeypatch.setattr(
            routes, "get_contract_names", lambda org, ids: dict(names or {})
        )

    return setup


def test_a_thread_carries_its_contract_and_opening_question(client, listing):
    listing(
        conversations=[a_conversation()],
        titles={"conv-1": "How do I end it?"},
        names={"contract-1": "Master Services Agreement"},
    )

    response = client.get("/api/contracts/conversations")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["id"] == "conv-1"
    assert item["contract_id"] == "contract-1"
    assert item["contract_name"] == "Master Services Agreement"
    assert item["title"] == "How do I end it?"


def test_a_thread_whose_contract_is_gone_still_lists(client, listing):
    listing(conversations=[a_conversation()], titles={"conv-1": "How do I end it?"})

    item = client.get("/api/contracts/conversations").json()["items"][0]

    assert item["contract_name"] is None


def test_a_thread_with_nothing_said_in_it_has_no_title(client, listing):
    listing(conversations=[a_conversation()])

    item = client.get("/api/contracts/conversations").json()["items"][0]

    assert item["title"] is None


def test_the_page_is_reported_alongside_the_total(client, listing):
    listing(conversations=[a_conversation()], total=42)

    body = client.get("/api/contracts/conversations?page=2&page_size=5").json()

    assert body["page"] == 2
    assert body["page_size"] == 5
    assert body["total_items"] == 42


def test_the_page_asked_for_decides_the_offset(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        routes,
        "get_conversations_page",
        lambda org, offset, page_size: seen.update(offset=offset, page_size=page_size) or ([], 0),
    )
    monkeypatch.setattr(routes, "get_opening_questions", lambda org, ids: {})
    monkeypatch.setattr(routes, "get_contract_names", lambda org, ids: {})

    client.get("/api/contracts/conversations?page=3&page_size=10")

    assert seen == {"offset": 20, "page_size": 10}


def test_a_page_size_past_the_cap_is_refused(client, listing):
    listing()

    assert client.get("/api/contracts/conversations?page_size=500").status_code == 422


def test_the_listing_route_is_not_read_as_a_contract_id(client, listing):
    # "/conversations" would otherwise match "/{contract_id}"
    listing(conversations=[a_conversation()])

    body = client.get("/api/contracts/conversations").json()

    assert "items" in body


def test_deleting_a_thread_removes_it(client, monkeypatch):
    removed = {}
    monkeypatch.setattr(routes, "get_conversation", lambda org, cid: a_conversation())
    monkeypatch.setattr(
        routes, "delete_conversation", lambda org, cid: removed.update(id=cid)
    )

    response = client.delete("/api/contracts/conversations/conv-1")

    assert response.status_code == 204
    assert removed == {"id": "conv-1"}


def test_deleting_a_thread_that_is_not_there_is_a_404(client, monkeypatch):
    monkeypatch.setattr(routes, "get_conversation", lambda org, cid: None)
    monkeypatch.setattr(
        routes, "delete_conversation", lambda org, cid: pytest.fail("should not delete")
    )

    assert client.delete("/api/contracts/conversations/conv-1").status_code == 404
