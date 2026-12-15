import pytest
from azure.cosmos import exceptions

from app.data_access import conversations
from app.documents.enums import CitationTargetType, SenderType
from app.documents.shapes import Citation, ConversationDocument, MessageDocument

ORG = "00000000-0000-0000-0000-000000000001"


class StubContainer:
    def __init__(self, rows=()):
        self._rows = list(rows)
        self.batches = []
        self.queries = []
        self.queried_partitions = []

    def query_items(self, query, parameters, partition_key):
        self.queries.append(query)
        self.queried_partitions.append(partition_key)
        return list(self._rows)

    def execute_item_batch(self, batch_operations, partition_key):
        self.batches.append((list(batch_operations), partition_key))


@pytest.fixture
def container(monkeypatch):
    def use(rows=()):
        stub = StubContainer(rows)
        monkeypatch.setattr(conversations, "get_contracts_container", lambda: stub)
        return stub

    return use


def a_thread():
    return ConversationDocument(
        id="conv-1", organization_id=ORG, contract_id="contract-1"
    ).to_item()


def a_message(sequence=0, sender=SenderType.USER, text="How do I end it?", citations=()):
    return MessageDocument(
        id=f"message-{sequence}",
        organization_id=ORG,
        conversation_id="conv-1",
        sender_type=sender,
        sequence=sequence,
        text=text,
        citations=list(citations),
    ).to_item()


def written_documents(stub):
    operations, _ = stub.batches[0]
    return [item for _, (item,) in operations]


def test_a_missing_conversation_is_none(container):
    container([])

    assert conversations.get_conversation(ORG, "conv-1") is None


def test_a_stored_conversation_comes_back_as_a_document(container):
    container([a_thread()])

    conversation = conversations.get_conversation(ORG, "conv-1")

    assert conversation.id == "conv-1"
    assert conversation.contract_id == "contract-1"


def test_the_read_stays_inside_the_callers_partition(container):
    stub = container([])

    conversations.get_conversation(ORG, "conv-1")

    assert stub.queried_partitions == [ORG]


def test_a_thread_with_no_messages_reads_as_empty(container):
    container([])

    assert conversations.get_messages(ORG, "conv-1") == []


def test_stored_messages_come_back_as_documents(container):
    container([a_message(), a_message(1, SenderType.AI, "Thirty days [1].")])

    messages = conversations.get_messages(ORG, "conv-1")

    assert [message.text for message in messages] == ["How do I end it?", "Thirty days [1]."]
    assert [message.sender_type for message in messages] == [SenderType.USER, SenderType.AI]


def test_a_citation_survives_the_round_trip(container):
    citation = Citation(target_type=CitationTargetType.CHUNK, target_id="chunk-1", page_number=4)
    container([a_message(1, SenderType.AI, "Thirty days [1].", [citation])])

    stored = conversations.get_messages(ORG, "conv-1")[0].citations[0]

    assert stored.target_type == CitationTargetType.CHUNK
    assert stored.target_id == "chunk-1"
    assert stored.page_number == 4


def test_the_messages_are_read_in_thread_order(container):
    # Cosmos does the sorting, so what matters is that the query asks for it
    stub = container([])

    conversations.get_messages(ORG, "conv-1")

    assert "ORDER BY c.sequence" in stub.queries[0]


def test_a_new_conversation_starts_empty_and_unsaved(container):
    stub = container()

    conversation = conversations.start_conversation(ORG, "contract-1")

    assert conversation.contract_id == "contract-1"
    assert conversation.organization_id == ORG
    # nothing to save until it has a message
    assert stub.batches == []


def test_two_new_conversations_do_not_share_an_id(container):
    container()

    first = conversations.start_conversation(ORG, "contract-1")
    second = conversations.start_conversation(ORG, "contract-1")

    assert first.id != second.id


def test_a_message_belongs_to_its_thread(container):
    container()
    conversation = conversations.start_conversation(ORG, "contract-1")

    message = conversations.build_message(conversation, SenderType.USER, "How do I end it?", 0)

    assert message.conversation_id == conversation.id
    assert message.organization_id == ORG
    assert message.sender_type == SenderType.USER
    assert message.sequence == 0


def test_two_messages_do_not_share_an_id(container):
    container()
    conversation = conversations.start_conversation(ORG, "contract-1")

    first = conversations.build_message(conversation, SenderType.USER, "q", 0)
    second = conversations.build_message(conversation, SenderType.AI, "a", 1)

    assert first.id != second.id


def test_the_thread_and_its_messages_are_written_together(container):
    stub = container()
    conversation = conversations.start_conversation(ORG, "contract-1")
    asked = conversations.build_message(conversation, SenderType.USER, "q", 0)
    replied = conversations.build_message(conversation, SenderType.AI, "a", 1)

    conversations.save_exchange(conversation, [asked, replied])

    # one batch, so a message cannot be stored against a conversation that was not
    assert len(stub.batches) == 1
    operations, partition_key = stub.batches[0]
    assert partition_key == ORG
    assert [kind for kind, _ in operations] == ["upsert", "create", "create"]


def test_saving_moves_the_updated_time(container):
    container()
    conversation = conversations.start_conversation(ORG, "contract-1")
    before = conversation.updated_at

    conversations.save_exchange(
        conversation, [conversations.build_message(conversation, SenderType.USER, "q", 0)]
    )

    assert conversation.updated_at >= before


def test_what_is_written_is_camelcase_for_cosmos(container):
    stub = container()
    conversation = conversations.start_conversation(ORG, "contract-1")
    citation = Citation(target_type=CitationTargetType.CHUNK, target_id="chunk-1", page_number=4)
    replied = conversations.build_message(conversation, SenderType.AI, "a [1]", 1, [citation])

    conversations.save_exchange(conversation, [replied])

    thread, message = written_documents(stub)
    assert thread["contractId"] == "contract-1"
    assert message["conversationId"] == conversation.id
    assert message["senderType"] == "ai"
    assert message["citations"][0]["targetType"] == "chunk"
    assert message["citations"][0]["targetId"] == "chunk-1"
    assert "sender_type" not in message


def test_a_messages_id_carries_its_place_in_the_thread(container):
    container()
    conversation = conversations.start_conversation(ORG, "contract-1")

    message = conversations.build_message(conversation, SenderType.USER, "q", 3)

    # Cosmos rejects a second create on the same id, so a place can only be taken once
    assert message.id == f"{conversation.id}-message-3"


class ConflictingContainer(StubContainer):
    """Rejects the first write the way Cosmos does when a sequence is already taken."""

    def __init__(self, rows=(), failures=1):
        super().__init__(rows)
        self.failures = failures

    def execute_item_batch(self, batch_operations, partition_key):
        if self.failures > 0:
            self.failures -= 1
            self.batches.append((list(batch_operations), partition_key))
            raise exceptions.CosmosBatchOperationError(
                error_index=1, headers={}, status_code=409,
                message="conflict", operation_responses=[],
            )
        super().execute_item_batch(batch_operations, partition_key)


def use_conflicting(monkeypatch, rows=(), failures=1):
    stub = ConflictingContainer(rows, failures)
    monkeypatch.setattr(conversations, "get_contracts_container", lambda: stub)
    return stub


def test_a_question_that_lost_the_race_is_written_after_the_one_that_won(monkeypatch):
    # the winner's two messages are already in the thread when we look again
    stub = use_conflicting(monkeypatch, rows=[a_message(0), a_message(1)])
    conversation = conversations.start_conversation(ORG, "contract-1")
    asked = conversations.build_message(conversation, SenderType.USER, "mine", 0)
    replied = conversations.build_message(conversation, SenderType.AI, "answer", 1)

    saved = conversations.save_exchange(conversation, [asked, replied])

    assert [message.sequence for message in saved] == [2, 3]
    assert saved[0].id == f"{conversation.id}-message-2"
    assert len(stub.batches) == 2


def test_the_text_survives_being_renumbered(monkeypatch):
    use_conflicting(monkeypatch, rows=[a_message(0)])
    conversation = conversations.start_conversation(ORG, "contract-1")
    citation = Citation(target_type=CitationTargetType.CHUNK, target_id="chunk-1", page_number=4)
    replied = conversations.build_message(conversation, SenderType.AI, "an answer [1]", 1, [citation])

    saved = conversations.save_exchange(conversation, [replied])

    assert saved[0].text == "an answer [1]"
    assert saved[0].citations[0].target_id == "chunk-1"


def test_a_thread_that_keeps_losing_gives_up_rather_than_spinning(monkeypatch):
    use_conflicting(monkeypatch, rows=[a_message(0)], failures=conversations.SAVE_ATTEMPTS)
    conversation = conversations.start_conversation(ORG, "contract-1")
    asked = conversations.build_message(conversation, SenderType.USER, "q", 0)

    with pytest.raises(exceptions.CosmosBatchOperationError):
        conversations.save_exchange(conversation, [asked])
