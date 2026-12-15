import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.documents.enums import CitationTargetType, SenderType
from app.documents.shapes import Citation, ConversationDocument, MessageDocument
from app.main import app

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
CONVERSATION_ID = "conv-1"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def stub_contract_lookup(monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, contract_id: {"id": contract_id})
    yield


def a_thread(contract_id=CONTRACT_ID):
    return ConversationDocument(
        id=CONVERSATION_ID, organization_id=ORG, contract_id=contract_id
    )


def a_message(sequence, sender, text, citations=()):
    return MessageDocument(
        id=f"message-{sequence}",
        organization_id=ORG,
        conversation_id=CONVERSATION_ID,
        sender_type=sender,
        sequence=sequence,
        text=text,
        citations=list(citations),
    )


def stub_thread(monkeypatch, conversation, messages=()):
    monkeypatch.setattr(routes, "get_conversation", lambda org, conversation_id: conversation)
    monkeypatch.setattr(routes, "get_messages", lambda org, conversation_id: list(messages))


def read(client, conversation_id=CONVERSATION_ID):
    return client.get(f"/api/contracts/{CONTRACT_ID}/conversations/{conversation_id}")


def test_the_thread_comes_back_in_order(client, monkeypatch):
    stub_thread(
        monkeypatch,
        a_thread(),
        [
            a_message(0, SenderType.USER, "How do I end it?"),
            a_message(1, SenderType.AI, "Thirty days [1]."),
        ],
    )

    response = read(client)

    assert response.status_code == 200
    body = response.json()
    assert [message["text"] for message in body["messages"]] == [
        "How do I end it?",
        "Thirty days [1].",
    ]
    assert [message["sender_type"] for message in body["messages"]] == ["user", "ai"]


def test_an_answer_carries_what_it_cited(client, monkeypatch):
    citation = Citation(target_type=CitationTargetType.CHUNK, target_id="chunk-1", page_number=4)
    stub_thread(monkeypatch, a_thread(), [a_message(0, SenderType.AI, "Thirty days [1].", [citation])])

    body = read(client).json()

    assert body["messages"][0]["citations"] == [
        {"target_type": "chunk", "target_id": "chunk-1", "page_number": 4}
    ]


def test_a_thread_nobody_has_asked_in_yet_is_empty(client, monkeypatch):
    stub_thread(monkeypatch, a_thread(), [])

    body = read(client).json()

    assert body["id"] == CONVERSATION_ID
    assert body["contract_id"] == CONTRACT_ID
    assert body["messages"] == []


def test_404_when_the_thread_does_not_exist(client, monkeypatch):
    stub_thread(monkeypatch, None)

    assert read(client, "missing").status_code == 404


def test_404_when_the_thread_belongs_to_another_contract(client, monkeypatch):
    stub_thread(monkeypatch, a_thread(contract_id="contract-2"))

    assert read(client).status_code == 404


def test_404_when_the_contract_does_not_exist(client, monkeypatch):
    monkeypatch.setattr(routes, "get_contract_by_id", lambda org, contract_id: None)
    stub_thread(monkeypatch, a_thread())

    assert read(client).status_code == 404
