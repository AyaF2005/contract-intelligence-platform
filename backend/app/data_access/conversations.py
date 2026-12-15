from uuid import uuid4

from azure.cosmos import exceptions

from app.core.cosmos import get_contracts_container
from app.documents.enums import AnswerMode, DocumentType, SenderType
from app.documents.shapes import (
    Citation,
    ConversationDocument,
    MessageDocument,
    utc_now,
)

# a thread always opens with the question that started it
OPENING_SEQUENCE = 0


def get_conversation(organization_id: str, conversation_id: str) -> ConversationDocument | None:
    rows = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.CONVERSATION.value},
                {"name": "@id", "value": conversation_id},
            ],
            partition_key=organization_id,
        )
    )
    return ConversationDocument.model_validate(rows[0]) if rows else None


def get_messages(organization_id: str, conversation_id: str) -> list[MessageDocument]:
    """Every message in one thread, in the order they were sent."""
    rows = get_contracts_container().query_items(
        query=(
            "SELECT * FROM c WHERE c.type = @type AND c.conversationId = @conversation "
            "ORDER BY c.sequence"
        ),
        parameters=[
            {"name": "@type", "value": DocumentType.MESSAGE.value},
            {"name": "@conversation", "value": conversation_id},
        ],
        partition_key=organization_id,
    )
    return [MessageDocument.model_validate(row) for row in rows]


def get_conversations_page(
    organization_id: str, offset: int, page_size: int
) -> tuple[list[ConversationDocument], int]:
    """One page of the organization's threads, most recently used first."""
    container = get_contracts_container()
    parameters = [{"name": "@type", "value": DocumentType.CONVERSATION.value}]

    total_items = list(
        container.query_items(
            query="SELECT VALUE COUNT(1) FROM c WHERE c.type = @type",
            parameters=parameters,
            partition_key=organization_id,
        )
    )[0]

    rows = container.query_items(
        query=(
            "SELECT * FROM c WHERE c.type = @type "
            "ORDER BY c.updatedAt DESC OFFSET @offset LIMIT @limit"
        ),
        parameters=[
            *parameters,
            {"name": "@offset", "value": offset},
            {"name": "@limit", "value": page_size},
        ],
        partition_key=organization_id,
    )
    return [ConversationDocument.model_validate(row) for row in rows], total_items


def get_opening_questions(
    organization_id: str, conversation_ids: list[str]
) -> dict[str, str]:
    """What each thread opened with, which is what names it in a list.

    Fetched for the whole page at once rather than a query per thread.
    """
    if not conversation_ids:
        return {}

    rows = get_contracts_container().query_items(
        query=(
            "SELECT c.conversationId, c.text FROM c WHERE c.type = @type "
            "AND c.sequence = @opening AND ARRAY_CONTAINS(@ids, c.conversationId)"
        ),
        parameters=[
            {"name": "@type", "value": DocumentType.MESSAGE.value},
            {"name": "@opening", "value": OPENING_SEQUENCE},
            {"name": "@ids", "value": conversation_ids},
        ],
        partition_key=organization_id,
    )
    return {row["conversationId"]: row["text"] for row in rows}


def delete_conversation(organization_id: str, conversation_id: str) -> None:
    """Removes a thread and everything said in it."""
    container = get_contracts_container()
    # messages first: a thread left without them can be deleted again, where
    # messages left without their thread are unreachable
    for message in get_messages(organization_id, conversation_id):
        container.delete_item(item=message.id, partition_key=organization_id)
    container.delete_item(item=conversation_id, partition_key=organization_id)


def start_conversation(
    organization_id: str, contract_id: str | None = None
) -> ConversationDocument:
    """A new empty thread. Not saved until it has a message to save with it."""
    return ConversationDocument(
        id=str(uuid4()),
        organization_id=organization_id,
        contract_id=contract_id,
    )


# a thread is written to from one request at a time under normal use, but two
# questions can still land together, so the write is retried rather than trusted
SAVE_ATTEMPTS = 3


def message_id(conversation_id: str, sequence: int) -> str:
    """A message's place in its thread, which is also what keeps its id unique."""
    return f"{conversation_id}-message-{sequence}"


def build_message(
    conversation: ConversationDocument,
    sender_type: SenderType,
    text: str,
    sequence: int,
    citations: list[Citation] | None = None,
    answer_mode: AnswerMode | None = None,
) -> MessageDocument:
    return MessageDocument(
        id=message_id(conversation.id, sequence),
        organization_id=conversation.organization_id,
        conversation_id=conversation.id,
        sender_type=sender_type,
        sequence=sequence,
        text=text,
        citations=citations or [],
        answer_mode=answer_mode,
    )


def save_exchange(
    conversation: ConversationDocument, messages: list[MessageDocument]
) -> list[MessageDocument]:
    """
    Writes the thread and the messages it gained together.

    One batch on the organization's partition, so a message can never end up
    stored against a conversation that was not. Because a message's id carries
    its sequence, two questions asked in one thread at once cannot both take the
    same place in it: the second batch is rejected whole, and is retried onto the
    end of the thread as it now stands.
    """
    for attempt in range(SAVE_ATTEMPTS):
        conversation.updated_at = utc_now()
        try:
            get_contracts_container().execute_item_batch(
                batch_operations=[
                    ("upsert", (conversation.to_item(),)),
                    *[("create", (message.to_item(),)) for message in messages],
                ],
                partition_key=conversation.organization_id,
            )
            return messages
        except exceptions.CosmosBatchOperationError:
            if attempt == SAVE_ATTEMPTS - 1:
                raise
            messages = _after_what_arrived_first(conversation, messages)


def _after_what_arrived_first(
    conversation: ConversationDocument, messages: list[MessageDocument]
) -> list[MessageDocument]:
    """The same messages, renumbered onto the end of the thread as it now reads."""
    start = len(get_messages(conversation.organization_id, conversation.id))
    return [
        message.model_copy(
            update={
                "sequence": start + offset,
                "id": message_id(conversation.id, start + offset),
            }
        )
        for offset, message in enumerate(messages)
    ]
