import pytest

from app.documents.enums import ProcessingStatus
from app.services import ask as ask_service
from app.services.ask import ContractNotReadyError, ask_contract

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"


def a_version(status: ProcessingStatus = ProcessingStatus.DONE) -> dict:
    return {"id": "version-1", "contractId": CONTRACT_ID, "processingStatus": status.value}


def searchable(version: dict | None = a_version):
    """What the org looks like with one contract in it."""
    current = {} if version is None else {CONTRACT_ID: version}
    return lambda org: ([{"id": CONTRACT_ID, "name": "A contract"}], current)


def a_row(score: float, chunk_id: str = "chunk-1") -> dict:
    return {"id": chunk_id, "text": "some passage text", "pageNumber": 3, "score": score}


@pytest.fixture(autouse=True)
def stub_retrieval(monkeypatch):
    # the reranker would load a model, and the text search has its own tests
    monkeypatch.setattr(ask_service, "hybrid_search_chunks",
                        lambda org, vid, embedding, text, top_k: [])
    monkeypatch.setattr(ask_service, "rerank", lambda question, found, top_k: found[:top_k])
    monkeypatch.setattr(ask_service, "answer_across_contracts", lambda org, q: None)


@pytest.fixture(autouse=True)
def stub_embedding(monkeypatch):
    # Tests shouldn't need the real model loaded; only the shape of the vector matters.
    monkeypatch.setattr(ask_service, "embed_text", lambda text: [0.1, 0.2, 0.3])


@pytest.fixture(autouse=True)
def stub_conversation(monkeypatch):
    # nothing is stored here; what gets written is covered in test_ask_conversation
    monkeypatch.setattr(ask_service, "save_exchange", lambda conversation, messages: conversation)


def test_raises_when_the_contract_has_no_version_yet(monkeypatch):
    monkeypatch.setattr(ask_service, "get_contracts_with_current_versions", searchable(None))

    with pytest.raises(ContractNotReadyError):
        ask_contract(ORG, CONTRACT_ID, "what is the term?")


def test_raises_when_the_version_has_not_finished_processing(monkeypatch):
    monkeypatch.setattr(
        ask_service,
        "get_contracts_with_current_versions",
        searchable(a_version(ProcessingStatus.EXTRACTING)),
    )

    with pytest.raises(ContractNotReadyError):
        ask_contract(ORG, CONTRACT_ID, "what is the term?")


def test_returns_the_top_passages_in_score_order(monkeypatch):
    rows = [a_row(0.91, "chunk-1"), a_row(0.85, "chunk-2"), a_row(0.5, "chunk-3")]
    monkeypatch.setattr(ask_service, "get_contracts_with_current_versions", searchable(a_version()))
    captured = {}

    def fake_search(org, version_id, embedding, top_k):
        captured["org"] = org
        captured["version_id"] = version_id
        captured["embedding"] = embedding
        captured["top_k"] = top_k
        return rows

    monkeypatch.setattr(ask_service, "search_chunks_by_vector", fake_search)

    result = ask_contract(ORG, CONTRACT_ID, "what is the termination notice period?")

    assert [p.chunk_id for p in result.passages] == ["chunk-1", "chunk-2", "chunk-3"]
    assert result.passages[0].page_number == 3
    assert result.passages[0].score == 0.91
    assert result.message is None
    assert captured["org"] == ORG
    assert captured["version_id"] == "version-1"
    assert captured["top_k"] == ask_service.CANDIDATES
    assert captured["embedding"] == [0.1, 0.2, 0.3]


def test_says_so_when_retrieval_came_back_with_nothing(monkeypatch):
    monkeypatch.setattr(ask_service, "get_contracts_with_current_versions", searchable(a_version()))
    monkeypatch.setattr(ask_service, "search_chunks_by_vector", lambda *a, **kw: [])

    result = ask_contract(ORG, CONTRACT_ID, "what is the term?")

    assert result.passages == []
    assert result.message == ask_service.NOTHING_RETRIEVED_MESSAGE


def test_weakly_scoring_passages_are_still_returned(monkeypatch):
    # they used to be dropped, which cost the question its answer as well
    rows = [a_row(0.1, "chunk-1"), a_row(0.05, "chunk-2")]
    monkeypatch.setattr(ask_service, "get_contracts_with_current_versions", searchable(a_version()))
    monkeypatch.setattr(ask_service, "search_chunks_by_vector", lambda *a, **kw: rows)

    result = ask_contract(ORG, CONTRACT_ID, "what color is the sky?")

    assert [p.chunk_id for p in result.passages] == ["chunk-1", "chunk-2"]
    assert result.message is None
