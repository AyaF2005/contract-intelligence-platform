from datetime import datetime

from pydantic import BaseModel

from app.documents.enums import AnswerMode, CitationTargetType, SenderType


class CitationResponse(BaseModel):
    target_type: CitationTargetType
    target_id: str
    page_number: int | None = None


class MessageResponse(BaseModel):
    id: str
    sender_type: SenderType
    text: str
    # empty on anything the user sent, and on an answer that cited nothing
    citations: list[CitationResponse] = []
    # only on an answer, and absent on any stored before answers had a mode
    answer_mode: AnswerMode | None = None
    created_at: datetime


class ConversationSummaryResponse(BaseModel):
    """One thread as it appears in a list, without the messages themselves."""

    id: str
    # None on a thread asked across every contract rather than about one
    contract_id: str | None = None
    # missing on an every-contract thread, and if the contract was deleted
    contract_name: str | None = None
    # the question the thread opened with, which is what it is recognised by
    title: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationSummaryResponse]
    page: int
    page_size: int
    total_items: int


class ConversationResponse(BaseModel):
    id: str
    contract_id: str | None = None
    messages: list[MessageResponse]
    created_at: datetime
    updated_at: datetime
