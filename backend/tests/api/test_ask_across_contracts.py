"""The routes for asking across every contract, and reading any thread back."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.shapes import ConversationDocument
from app.main import app
from app.schemas.ask import AskResponse
from app.services.ask import ContractNotReadyError, ConversationNotFoundError

ORG = "00000000-0000-0000-0000-000000000001"
WHEN = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def client():
    return TestClient(app)


def an_answer(conversation_id="conv-1"):
    return AskResponse(conversation_id=conversation_id, passages=[], answer="An answer.")


def test_asking_across_contracts_passes_no_contract(client, monkeypatch):
    seen = {}

    def record(org, contract_id, question, conversation_id):
        seen.update(org=org, contract_id=contract_id, question=question)
        return an_answer()

    monkeypatch.setattr(routes, "ask_contract", record)

    response = client.post("/api/contracts/ask", json={"question": "what do these say?"})

    assert response.status_code == 200
    assert seen["contract_id"] is None
    assert seen["question"] == "what do these say?"


def test_the_ask_route_is_not_read_as_a_contract_id(client, monkeypatch):
    # "/ask" would otherwise match "/{contract_id}"
    monkeypatch.setattr(routes, "ask_contract", lambda *a, **kw: an_answer())

    assert client.post("/api/contracts/ask", json={"question": "hello"}).status_code == 200


def test_a_thread_is_carried_on_across_contracts(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        routes,
        "ask_contract",
        lambda org, cid, q, conv: seen.update(conversation_id=conv) or an_answer(),
    )

    client.post(
        "/api/contracts/ask",
        json={"question": "and for cause?", "conversation_id": "conv-9"},
    )

    assert seen["conversation_id"] == "conv-9"


def test_409_when_nothing_has_finished_processing(client, monkeypatch):
    def refuse(org, cid, question, conversation_id):
        raise ContractNotReadyError

    monkeypatch.setattr(routes, "ask_contract", refuse)

    response = client.post("/api/contracts/ask", json={"question": "anything"})

    assert response.status_code == 409


def test_404_when_the_thread_is_not_this_organizations(client, monkeypatch):
    def refuse(org, cid, question, conversation_id):
        raise ConversationNotFoundError

    monkeypatch.setattr(routes, "ask_contract", refuse)

    response = client.post(
        "/api/contracts/ask",
        json={"question": "anything", "conversation_id": "conv-1"},
    )

    assert response.status_code == 404


def test_a_thread_can_be_read_without_naming_a_contract(client, monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_conversation",
        lambda org, cid: ConversationDocument(
            id="conv-1", organization_id=ORG, contract_id=None, created_at=WHEN, updated_at=WHEN
        ),
    )
    monkeypatch.setattr(routes, "get_messages", lambda org, cid: [])

    response = client.get("/api/contracts/conversations/conv-1")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "conv-1"
    assert body["contract_id"] is None


def test_reading_a_thread_that_is_not_there_is_a_404(client, monkeypatch):
    monkeypatch.setattr(routes, "get_conversation", lambda org, cid: None)

    assert client.get("/api/contracts/conversations/conv-1").status_code == 404
