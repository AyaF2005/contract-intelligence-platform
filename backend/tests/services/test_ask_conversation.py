import json

import pytest

from app.documents.enums import CitationTargetType, ProcessingStatus, SenderType
from app.documents.shapes import ConversationDocument, MessageDocument
from app.schemas.ask import AnswerMode, Passage, WrittenAnswer
from app.services import ask


def written(answer, mode="grounded"):
    """The JSON the model is told to reply with."""
    return json.dumps({"mode": mode, "answer": answer})

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"


def a_row(chunk_id="chunk-1", score=0.7):
    return {"id": chunk_id, "text": "Either party may terminate.", "pageNumber": 4, "score": score}


def a_thread(contract_id=CONTRACT_ID):
    return ConversationDocument(id="conv-1", organization_id=ORG, contract_id=contract_id)


def messages(*texts):
    """A thread that alternates question, answer, question, answer."""
    return [
        MessageDocument(
            id=f"message-{sequence}",
            organization_id=ORG,
            conversation_id="conv-1",
            sender_type=SenderType.USER if sequence % 2 == 0 else SenderType.AI,
            sequence=sequence,
            text=text,
        )
        for sequence, text in enumerate(texts)
    ]


@pytest.fixture
def asking(monkeypatch):
    """ask_contract with retrieval, the model and the thread's storage stubbed."""
    seen = {"searched": [], "prompts": [], "saved": []}

    def setup(rows=None, stored=None, history=(), answer="Thirty days notice [1].",
              mode="grounded"):
        rows = [a_row()] if rows is None else list(rows)
        monkeypatch.setattr(ask, "get_contracts_with_current_versions",
                            lambda org: ([{"id": CONTRACT_ID, "name": "A contract"}],
                                         {CONTRACT_ID: {"id": "v1",
                                                        "processingStatus": ProcessingStatus.DONE.value}}))
        monkeypatch.setattr(ask, "embed_text", lambda text: seen["searched"].append(text) or [0.1] * 384)
        # counting is its own service, with its own tests
        monkeypatch.setattr(ask, "answer_across_contracts", lambda org, q: None)
        monkeypatch.setattr(ask, "search_chunks_by_vector", lambda org, vid, embedding, top_k: list(rows))
        monkeypatch.setattr(ask, "hybrid_search_chunks",
                            lambda org, vid, embedding, text, top_k: [])
        monkeypatch.setattr(ask, "rerank", lambda question, found, top_k: found[:top_k])
        monkeypatch.setattr(ask, "get_completion",
                            lambda prompt, system=None: seen["prompts"].append(prompt)
                            or written(answer, mode))
        monkeypatch.setattr(ask, "get_conversation", lambda org, conversation_id: stored)
        monkeypatch.setattr(ask, "get_messages", lambda org, conversation_id: list(history))
        monkeypatch.setattr(ask, "save_exchange",
                            lambda conversation, new: seen["saved"].extend(new) or conversation)
        return seen

    return setup


def test_a_question_without_a_thread_starts_one(asking):
    asking()

    response = ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    assert response.conversation_id


def test_two_first_questions_do_not_share_a_thread(asking):
    asking()

    first = ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")
    second = ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    assert first.conversation_id != second.conversation_id


def test_a_follow_up_stays_in_the_thread_it_was_given(asking):
    asking(stored=a_thread(), history=messages("How do I end it?", "Thirty days [1]."))

    response = ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")

    assert response.conversation_id == "conv-1"


def test_the_earlier_messages_reach_the_model(asking):
    seen = asking(stored=a_thread(), history=messages("How do I end it?", "Thirty days [1]."))

    ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")

    prompt = seen["prompts"][0]
    assert "How do I end it?" in prompt
    assert "Thirty days [1]." in prompt
    assert "And for cause?" in prompt


def test_the_earlier_questions_are_searched_with_the_new_one(asking):
    # "And for cause?" on its own matches nothing in the contract
    seen = asking(stored=a_thread(), history=messages("How do I end it?", "Thirty days [1]."))

    ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")

    with_history = seen["searched"][-1]
    assert "How do I end it?" in with_history
    assert "And for cause?" in with_history


def test_the_answers_are_left_out_of_the_search(asking):
    # only what was asked steers retrieval, an answer would drag it off course
    seen = asking(stored=a_thread(), history=messages("How do I end it?", "Thirty days [1]."))

    ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")

    assert all("Thirty days [1]." not in text for text in seen["searched"])


def test_a_first_question_is_searched_once_on_its_own(asking):
    seen = asking()

    ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    assert seen["searched"] == ["How do I end it?"]


def test_a_new_subject_is_still_searched_without_the_thread_behind_it(asking):
    # asking about rest days after two questions about notice must not only
    # search for notice, or the rest day passage is never found
    seen = asking(stored=a_thread(), history=messages("How do I end it?", "Thirty days [1]."))

    ask.ask_contract(ORG, CONTRACT_ID, "How many rest days are there?", conversation_id="conv-1")

    assert "How many rest days are there?" in seen["searched"]


def test_only_the_recent_questions_steer_the_search(asking):
    older = messages("question 0", "answer 0", "question 1", "answer 1", "question 2", "answer 2")
    seen = asking(stored=a_thread(), history=older)

    ask.ask_contract(ORG, CONTRACT_ID, "the new one", conversation_id="conv-1")

    with_history = seen["searched"][-1]
    assert "question 0" not in with_history
    assert "question 2" in with_history


def test_the_model_only_sees_the_last_few_messages(asking):
    older = messages(*[f"message {number}" for number in range(20)])
    seen = asking(stored=a_thread(), history=older)

    ask.ask_contract(ORG, CONTRACT_ID, "the new one", conversation_id="conv-1")

    assert "message 0" not in seen["prompts"][0]
    assert "message 19" in seen["prompts"][0]


def test_the_question_and_its_answer_are_both_stored(asking):
    seen = asking()

    ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    asked, replied = seen["saved"]
    assert asked.sender_type == SenderType.USER
    assert asked.text == "How do I end it?"
    assert replied.sender_type == SenderType.AI
    assert replied.text == "Thirty days notice [1]."


def test_a_reply_follows_the_question_it_answers(asking):
    seen = asking(stored=a_thread(), history=messages("earlier question", "earlier answer"))

    ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")

    assert [message.sequence for message in seen["saved"]] == [2, 3]


def test_the_stored_answer_carries_what_it_cited(asking):
    seen = asking(rows=[a_row("chunk-1"), a_row("chunk-2")], answer="It says so [2].")

    ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    citation = seen["saved"][1].citations[0]
    assert citation.target_type == CitationTargetType.CHUNK
    assert citation.target_id == "chunk-2"
    assert citation.page_number == 4


def test_the_stored_answer_remembers_how_it_was_written(asking):
    # a thread reopened later has to know which answers came from the contract
    seen = asking(answer="Thirty days [1].")

    ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    assert seen["saved"][1].answer_mode == AnswerMode.GROUNDED


def test_a_stored_general_answer_is_marked_as_one(asking):
    seen = asking(answer="Usually thirty days.", mode="general")

    ask.ask_contract(ORG, CONTRACT_ID, "How long is notice usually?")

    assert seen["saved"][1].answer_mode == AnswerMode.GENERAL


def test_the_question_itself_carries_no_mode(asking):
    seen = asking()

    ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    assert seen["saved"][0].answer_mode is None


def test_a_general_answer_is_stored_without_citations(asking):
    # the marker is left in on purpose: a general answer cites nothing even so
    seen = asking(rows=[a_row(score=0.05)], answer="Blue, though not per [1].", mode="general")

    response = ask.ask_contract(ORG, CONTRACT_ID, "what colour is the sky?")

    assert response.answer_mode == AnswerMode.GENERAL
    asked, replied = seen["saved"]
    assert asked.text == "what colour is the sky?"
    assert replied.text == "Blue, though not per [1]."
    assert replied.citations == []


def test_an_unreachable_model_leaves_the_question_with_no_reply(asking, monkeypatch):
    seen = asking()

    def explode(prompt, system=None):
        raise RuntimeError("OpenAI request failed")

    monkeypatch.setattr(ask, "get_completion", explode)

    response = ask.ask_contract(ORG, CONTRACT_ID, "How do I end it?")

    assert response.answer is None
    assert len(seen["saved"]) == 1
    assert seen["saved"][0].sender_type == SenderType.USER


def test_an_unknown_thread_is_refused(asking):
    asking(stored=None)

    with pytest.raises(ask.ConversationNotFoundError):
        ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")


def test_a_thread_from_another_contract_is_refused(asking):
    # it would answer from the wrong document
    asking(stored=a_thread(contract_id="contract-2"))

    with pytest.raises(ask.ConversationNotFoundError):
        ask.ask_contract(ORG, CONTRACT_ID, "And for cause?", conversation_id="conv-1")


def passages(*chunk_ids):
    return [Passage(chunk_id=chunk_id, text="text", score=0.7) for chunk_id in chunk_ids]


def grounded(answer):
    return WrittenAnswer(mode=AnswerMode.GROUNDED, answer=answer)


def test_citations_are_read_in_the_order_the_answer_makes_them():
    cited = ask.citations_for(grounded("First [2], then [1]."), passages("c1", "c2"))

    assert [citation.target_id for citation in cited] == ["c2", "c1"]


def test_a_passage_cited_twice_is_recorded_once():
    cited = ask.citations_for(grounded("[1] and again [1]."), passages("c1", "c2"))

    assert [citation.target_id for citation in cited] == ["c1"]


def test_a_citation_pointing_past_the_passages_is_ignored():
    assert ask.citations_for(grounded("As [9] says."), passages("c1")) == []


def test_an_answer_with_no_citations_records_none():
    assert ask.citations_for(grounded("It is not covered."), passages("c1")) == []


def test_a_general_answer_cites_nothing_even_when_it_carries_a_marker():
    general = WrittenAnswer(mode=AnswerMode.GENERAL, answer="Usually thirty days [1].")

    assert ask.citations_for(general, passages("c1")) == []


def test_an_unwritten_answer_cites_nothing():
    assert ask.citations_for(None, passages("c1")) == []
