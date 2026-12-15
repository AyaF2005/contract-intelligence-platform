import json

import pytest

from app.documents.enums import ProcessingStatus
from app.schemas.ask import AnswerMode, Passage
from app.services import ask


def written(answer, mode="grounded"):
    """The JSON the model is told to reply with."""
    return json.dumps({"mode": mode, "answer": answer})

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def passages():
    return [
        Passage(chunk_id="c1", text="Either party may terminate on thirty days notice.",
                page_number=11, score=0.72),
        Passage(chunk_id="c2", text="Termination does not affect accrued rights.",
                page_number=None, score=0.55),
    ]


@pytest.fixture
def answered(monkeypatch):
    """Runs ask_contract against a processed contract, with retrieval and the model stubbed."""
    def run(rows, completion=lambda prompt, system=None: written("An answer [1].")):
        monkeypatch.setattr(ask, "get_contracts_with_current_versions",
                            lambda org: ([{"id": "contract-1", "name": "A contract"}],
                                         {"contract-1": {"id": "v1",
                                                         "processingStatus": ProcessingStatus.DONE.value}}))
        monkeypatch.setattr(ask, "embed_text", lambda text: [0.1] * 384)
        # counting is its own service, with its own tests
        monkeypatch.setattr(ask, "answer_across_contracts", lambda org, q: None)
        monkeypatch.setattr(ask, "search_chunks_by_vector",
                            lambda org, vid, embedding, top_k: rows)
        monkeypatch.setattr(ask, "hybrid_search_chunks",
                            lambda org, vid, embedding, text, top_k: [])
        monkeypatch.setattr(ask, "rerank", lambda question, found, top_k: found[:top_k])
        monkeypatch.setattr(ask, "get_completion", completion)
        monkeypatch.setattr(ask, "save_exchange", lambda conversation, messages: conversation)
        return ask.ask_contract(ORG, "contract-1", "How do I end it?")

    return run


def row(chunk_id="c1", score=0.7, page=11):
    return {"id": chunk_id, "text": "Either party may terminate.", "pageNumber": page, "score": score}


def test_the_prompt_carries_every_passage(passages):
    prompt = ask.build_prompt("How do I end it?", passages)

    assert "Either party may terminate on thirty days notice." in prompt
    assert "Termination does not affect accrued rights." in prompt
    assert "How do I end it?" in prompt


def test_passages_are_numbered_so_the_answer_can_cite_them(passages):
    prompt = ask.build_prompt("q", passages)

    assert "[1]" in prompt
    assert "[2]" in prompt


def test_the_page_is_given_when_there_is_one(passages):
    prompt = ask.build_prompt("q", passages)

    assert "(page 11)" in prompt
    # the second passage has no page, so nothing is invented for it
    assert "(page None)" not in prompt


def test_the_model_is_told_to_answer_everything_but_keep_the_two_apart():
    system = ask.ANSWER_SYSTEM_PROMPT.lower()

    assert "answer every question" in system
    assert "never mix the two" in system
    # the point of the general mode: helpful, without putting words in the contract
    assert "state nothing as a term of this contract" in system


def test_the_model_is_told_it_cannot_see_the_contracts_themselves():
    # it only ever sees retrieved passages, so guessing which contract is
    # longest or riskiest reads as fact to someone who cannot see the guess
    system = ask.ANSWER_SYSTEM_PROMPT.lower()

    assert "which contracts exist, which is longest" in system
    assert "never pick one out as an example" in system


def test_an_answer_is_returned_with_the_passages(answered):
    response = answered([row()])

    assert response.answer == "An answer [1]."
    assert response.answer_mode == AnswerMode.GROUNDED
    assert len(response.passages) == 1


def test_the_answer_is_trimmed(answered):
    response = answered([row()], completion=lambda p, s=None: written("  padded answer  "))

    assert response.answer == "padded answer"


def test_a_reply_that_will_not_parse_leaves_the_passages_standing(answered):
    response = answered([row()], completion=lambda p, s=None: "not json at all")

    assert response.answer is None
    assert response.answer_mode is None
    assert len(response.passages) == 1


def test_a_model_failure_still_returns_the_passages(answered):
    def explode(prompt, system=None):
        raise RuntimeError("OpenAI request failed")

    response = answered([row()], completion=explode)

    assert response.answer is None
    assert len(response.passages) == 1


def test_a_weak_passage_is_still_asked_about(answered):
    called = []

    def record(prompt, system=None):
        called.append(prompt)
        return written("Not something this contract covers.", mode="general")

    response = answered([row(score=0.1)], completion=record)

    assert len(called) == 1
    assert response.answer == "Not something this contract covers."
    assert response.answer_mode == AnswerMode.GENERAL


def test_a_question_with_nothing_retrieved_is_still_answered(answered):
    called = []

    def record(prompt, system=None):
        called.append(prompt)
        return written("An NDA keeps shared information private.", mode="general")

    response = answered([], completion=record)

    assert len(called) == 1
    assert response.answer == "An NDA keeps shared information private."
    assert response.answer_mode == AnswerMode.GENERAL
    assert response.message == ask.NOTHING_RETRIEVED_MESSAGE


def test_the_model_is_told_when_nothing_was_retrieved(answered):
    called = []

    answered([], completion=lambda p, s=None: called.append(p) or written("x", mode="general"))

    assert "Nothing was retrieved for this question." in called[0]


def test_an_unprocessed_contract_is_still_refused(monkeypatch):
    monkeypatch.setattr(ask, "get_contracts_with_current_versions",
                        lambda org: ([{"id": "contract-1", "name": "A contract"}],
                                     {"contract-1": {"id": "v1", "processingStatus": "extracting"}}))

    with pytest.raises(ask.ContractNotReadyError):
        ask.ask_contract(ORG, "contract-1", "anything")
