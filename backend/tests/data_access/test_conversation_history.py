from datetime import datetime, timedelta, timezone

import pytest

from app.data_access import conversations as store
from app.documents.enums import SenderType
from app.documents.shapes import ConversationDocument, MessageDocument

ORG = "00000000-0000-0000-0000-000000000001"


class FakeContainer:
    """Just enough of the Cosmos container to answer the queries under test."""

    def __init__(self, items):
        self.items = list(items)
        self.deleted = []

    def query_items(self, query, parameters, partition_key):
        values = {p["name"]: p["value"] for p in parameters}

        if query.startswith("SELECT VALUE COUNT(1)"):
            return iter([len([i for i in self.items if i["type"] == values["@type"]])])

        rows = [i for i in self.items if i["type"] == values["@type"]]

        if "@conversation" in values:
            rows = [r for r in rows if r["conversationId"] == values["@conversation"]]
            rows.sort(key=lambda r: r["sequence"])

        if "@opening" in values:
            rows = [
                r
                for r in rows
                if r["sequence"] == values["@opening"]
                and r["conversationId"] in values["@ids"]
            ]

        if "ORDER BY c.updatedAt DESC" in query:
            rows.sort(key=lambda r: r["updatedAt"], reverse=True)
            offset, limit = values["@offset"], values["@limit"]
            rows = rows[offset : offset + limit]

        return iter(rows)

    def delete_item(self, item, partition_key):
        self.deleted.append(item)
        self.items = [i for i in self.items if i["id"] != item]


def a_conversation(conversation_id, minutes_ago, contract_id="contract-1"):
    when = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc) - timedelta(minutes=minutes_ago)
    return ConversationDocument(
        id=conversation_id,
        organization_id=ORG,
        contract_id=contract_id,
        created_at=when,
        updated_at=when,
    ).to_item()


def a_message(conversation_id, sequence, text):
    return MessageDocument(
        id=store.message_id(conversation_id, sequence),
        organization_id=ORG,
        conversation_id=conversation_id,
        sender_type=SenderType.USER if sequence % 2 == 0 else SenderType.AI,
        sequence=sequence,
        text=text,
    ).to_item()


@pytest.fixture
def container(monkeypatch):
    def use(items):
        fake = FakeContainer(items)
        monkeypatch.setattr(store, "get_contracts_container", lambda: fake)
        return fake

    return use


def test_threads_come_back_most_recently_used_first(container):
    container([a_conversation("older", 30), a_conversation("newer", 5)])

    found, total = store.get_conversations_page(ORG, 0, 20)

    assert [c.id for c in found] == ["newer", "older"]
    assert total == 2


def test_a_page_only_returns_its_own_slice(container):
    container([a_conversation(f"conv-{n}", n) for n in range(5)])

    found, total = store.get_conversations_page(ORG, 2, 2)

    assert [c.id for c in found] == ["conv-2", "conv-3"]
    # the count is of everything, not of the page
    assert total == 5


def test_a_thread_is_named_by_the_question_it_opened_with(container):
    container(
        [
            a_conversation("conv-1", 5),
            a_message("conv-1", 0, "How do I end it?"),
            a_message("conv-1", 1, "Thirty days [1]."),
            a_message("conv-1", 2, "And for cause?"),
        ]
    )

    assert store.get_opening_questions(ORG, ["conv-1"]) == {"conv-1": "How do I end it?"}


def test_opening_questions_are_fetched_for_the_whole_page_at_once(container):
    fake = container(
        [
            a_message("conv-1", 0, "first question"),
            a_message("conv-2", 0, "second question"),
        ]
    )
    calls = []
    original = fake.query_items
    fake.query_items = lambda **kw: calls.append(kw["query"]) or original(**kw)

    titles = store.get_opening_questions(ORG, ["conv-1", "conv-2"])

    assert titles == {"conv-1": "first question", "conv-2": "second question"}
    assert len(calls) == 1


def test_asking_for_no_threads_does_not_query(container):
    fake = container([])
    fake.query_items = lambda **kw: pytest.fail("should not have queried")

    assert store.get_opening_questions(ORG, []) == {}


def test_deleting_a_thread_takes_its_messages_with_it(container):
    fake = container(
        [
            a_conversation("conv-1", 5),
            a_message("conv-1", 0, "How do I end it?"),
            a_message("conv-1", 1, "Thirty days [1]."),
        ]
    )

    store.delete_conversation(ORG, "conv-1")

    assert fake.items == []
    # the thread goes last, so a failure part way leaves nothing unreachable
    assert fake.deleted[-1] == "conv-1"


def test_another_thread_is_left_alone(container):
    fake = container(
        [
            a_conversation("conv-1", 5),
            a_message("conv-1", 0, "mine"),
            a_conversation("conv-2", 9),
            a_message("conv-2", 0, "someone else's"),
        ]
    )

    store.delete_conversation(ORG, "conv-1")

    assert sorted(i["id"] for i in fake.items) == ["conv-2", "conv-2-message-0"]
