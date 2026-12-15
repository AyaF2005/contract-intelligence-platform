from pydantic import BaseModel, ConfigDict, Field

from app.documents.enums import AnswerMode

__all__ = ["AnswerMode", "AskRequest", "AskResponse", "Passage", "WrittenAnswer"]


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    # sent back from the previous answer to keep asking in the same thread
    conversation_id: str | None = None


class WrittenAnswer(BaseModel):
    """What the model returns: the answer, and which mode it wrote it in."""

    # the model pads its JSON often enough to be worth taking off here
    model_config = ConfigDict(str_strip_whitespace=True)

    mode: AnswerMode
    answer: str


class Passage(BaseModel):
    chunk_id: str
    text: str
    page_number: int | None = None
    score: float
    # which contract it came from, so an answer across all of them can say
    contract_id: str | None = None
    contract_name: str | None = None


class AskResponse(BaseModel):
    # the thread the question was asked in, started here if the request had none
    conversation_id: str
    passages: list[Passage]
    # None if the model could not be reached, in which case the passages still
    # stand on their own
    answer: str | None = None
    # how to read the answer above, and whether its citations mean anything
    answer_mode: AnswerMode | None = None
    # set when retrieval found nothing in this contract to answer from
    message: str | None = None
