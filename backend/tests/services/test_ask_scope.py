"""Asking across every contract rather than about one (Task 2193)."""

import json

import pytest

from app.documents.enums import ProcessingStatus
from app.services import ask

ORG = "00000000-0000-0000-0000-000000000001"


def written(answer="An answer [1].", mode="grounded"):
    return json.dumps({"mode": mode, "answer": answer})


def a_contract(contract_id, name, version_id, status=ProcessingStatus.DONE):
    return (
        {"id": contract_id, "name": name},
        {"id": version_id, "contractId": contract_id, "processingStatus": status.value},
    )


def an_org(*contracts):
    rows = [c for c, _ in contracts]
    current = {c["id"]: v for c, v in contracts}
    return lambda org: (rows, current)


def a_row(chunk_id, version_id, score, page=1):
    return {
        "id": chunk_id,
        "text": f"text of {chunk_id}",
        "pageNumber": page,
        "versionId": version_id,
        "score": score,
    }


@pytest.fixture
def asking(monkeypatch):
    """ask_contract with the org, every search and the model stubbed."""
    seen = {"scans": [], "vector": [], "hybrid": [], "prompts": []}

    def setup(org_contracts, scan_rows=None, chunks=None, answer=None):
        answer = written() if answer is None else answer
        monkeypatch.setattr(ask, "get_contracts_with_current_versions", an_org(*org_contracts))
        monkeypatch.setattr(ask, "embed_text", lambda text: [0.1] * 384)
        # counting is its own service, with its own tests
        monkeypatch.setattr(ask, "answer_across_contracts", lambda org, q: None)
        monkeypatch.setattr(ask, "save_exchange", lambda conversation, messages: conversation)
        # the real reranker would load a model; ordering is covered in its own tests
        monkeypatch.setattr(ask, "rerank", lambda question, rows, top_k: rows[:top_k])
        monkeypatch.setattr(
            ask,
            "get_completion",
            lambda prompt, system=None: seen["prompts"].append(prompt) or answer,
        )

        def fake_scan(org, version_ids, embedding, scan):
            seen["scans"].append({"version_ids": list(version_ids), "scan": scan})
            return list(scan_rows or [])

        def fake_vector(org, version_id, embedding, top_k):
            seen["vector"].append(version_id)
            return [row for row in (chunks or []) if row["versionId"] == version_id]

        def fake_hybrid(org, version_id, embedding, text, top_k):
            seen["hybrid"].append(version_id)
            return []

        monkeypatch.setattr(ask, "score_versions_by_vector", fake_scan)
        monkeypatch.setattr(ask, "search_chunks_by_vector", fake_vector)
        monkeypatch.setattr(ask, "hybrid_search_chunks", fake_hybrid)
        return seen

    return setup


def test_a_question_with_no_contract_scans_every_processed_one(asking):
    seen = asking(
        [a_contract("c1", "First", "v1"), a_contract("c2", "Second", "v2")],
        scan_rows=[a_row("chunk-1", "v1", 0.9)],
        chunks=[a_row("chunk-1", "v1", 0.9)],
    )

    ask.ask_contract(ORG, None, "what do these say?")

    assert sorted(seen["scans"][0]["version_ids"]) == ["v1", "v2"]


def test_a_contract_still_processing_is_never_searched(asking):
    seen = asking(
        [
            a_contract("c1", "Ready", "v1"),
            a_contract("c2", "Also ready", "v2"),
            a_contract("c3", "Still going", "v3", ProcessingStatus.EXTRACTING),
        ],
        scan_rows=[a_row("chunk-1", "v1", 0.9)],
        chunks=[a_row("chunk-1", "v1", 0.9)],
    )

    ask.ask_contract(ORG, None, "what do these say?")

    assert sorted(seen["scans"][0]["version_ids"]) == ["v1", "v2"]


def test_only_the_current_version_of_a_contract_is_read(asking):
    # a superseded version answering for the contract that replaced it would be
    # the worst kind of wrong: confident, sourced, and out of date
    seen = asking(
        [a_contract("c1", "First", "v1-version-2")],
        chunks=[a_row("chunk-1", "v1-version-2", 0.9)],
    )

    ask.ask_contract(ORG, None, "what does it say?")

    assert seen["vector"] == ["v1-version-2"]


def test_an_organization_with_nothing_processed_is_refused(asking):
    asking([a_contract("c1", "Not ready", "v1", ProcessingStatus.EXTRACTING)])

    with pytest.raises(ask.ContractNotReadyError):
        ask.ask_contract(ORG, None, "anything")


def test_an_empty_organization_is_refused(asking):
    asking([])

    with pytest.raises(ask.ContractNotReadyError):
        ask.ask_contract(ORG, None, "anything")


def test_a_contract_far_from_the_question_is_not_read(asking):
    contracts = [a_contract(f"c{n}", f"Contract {n}", f"v{n}") for n in range(1, 5)]
    # v1 and v2 are close to the question, v3 and v4 are nowhere near it
    scan = [
        a_row("a", "v1", 0.80),
        a_row("b", "v2", 0.72),
        a_row("c", "v3", 0.30),
        a_row("d", "v4", 0.10),
    ]
    seen = asking(contracts, scan_rows=scan, chunks=scan)

    ask.ask_contract(ORG, None, "what do these say?")

    assert seen["vector"] == ["v1", "v2"]


def test_every_contract_near_the_question_is_read(asking):
    # the shortlist follows the scores, so a question touching eight contracts
    # is not cut down to an arbitrary five
    contracts = [a_contract(f"c{n}", f"Contract {n}", f"v{n}") for n in range(1, 9)]
    scan = [a_row(f"chunk-{n}", f"v{n}", 0.90 - n / 1000) for n in range(1, 9)]
    seen = asking(contracts, scan_rows=scan, chunks=scan)

    ask.ask_contract(ORG, None, "what do these say?")

    assert len(seen["vector"]) == 8


def test_no_more_than_the_shortlist_cap_is_read(asking):
    contracts = [a_contract(f"c{n}", f"Contract {n}", f"v{n}") for n in range(1, 30)]
    scan = [a_row(f"chunk-{n}", f"v{n}", 0.9) for n in range(1, 30)]
    seen = asking(contracts, scan_rows=scan, chunks=scan)

    ask.ask_contract(ORG, None, "what do these say?")

    assert len(seen["vector"]) == ask.MAX_SHORTLIST


def test_the_wide_pass_looks_far_past_what_it_will_read(asking):
    seen = asking(
        [a_contract("c1", "First", "v1"), a_contract("c2", "Second", "v2")],
        scan_rows=[a_row("chunk-1", "v1", 0.9)],
        chunks=[a_row("chunk-1", "v1", 0.9)],
    )

    ask.ask_contract(ORG, None, "what do these say?")

    assert seen["scans"][0]["scan"] == ask.SHORTLIST_SCAN


def test_both_searches_run_over_what_is_read(asking):
    seen = asking(
        [a_contract("c1", "First", "v1")],
        chunks=[a_row("chunk-1", "v1", 0.9)],
    )

    ask.ask_contract(ORG, None, "what does it say?")

    assert seen["vector"] == ["v1"]
    assert seen["hybrid"] == ["v1"]


def test_a_passage_says_which_contract_it_came_from(asking):
    asking(
        [a_contract("c1", "Acme MSA", "v1"), a_contract("c2", "Vendor NDA", "v2")],
        scan_rows=[a_row("chunk-1", "v2", 0.9)],
        chunks=[a_row("chunk-1", "v2", 0.9)],
    )

    response = ask.ask_contract(ORG, None, "what do these say?")

    assert response.passages[0].contract_name == "Vendor NDA"
    assert response.passages[0].contract_id == "c2"


def test_the_model_is_told_which_contract_each_passage_is_from(asking):
    seen = asking(
        [a_contract("c1", "Acme MSA", "v1")],
        chunks=[a_row("chunk-1", "v1", 0.9, page=7)],
    )

    ask.ask_contract(ORG, None, "what does it say?")

    assert "(Acme MSA, page 7)" in seen["prompts"][0]


def test_asking_about_one_contract_skips_the_wide_pass(asking):
    seen = asking(
        [a_contract("c1", "First", "v1"), a_contract("c2", "Second", "v2")],
        chunks=[a_row("chunk-1", "v1", 0.9)],
    )

    ask.ask_contract(ORG, "c1", "what does it say?")

    assert seen["scans"] == []
    assert seen["vector"] == ["v1"]


def test_a_thread_over_every_contract_is_not_tied_to_one(asking):
    asking(
        [a_contract("c1", "First", "v1")],
        chunks=[a_row("chunk-1", "v1", 0.9)],
    )

    response = ask.ask_contract(ORG, None, "what does it say?")

    assert response.conversation_id


def test_a_thread_about_one_contract_is_refused_for_all_of_them(asking, monkeypatch):
    from app.documents.shapes import ConversationDocument

    asking([a_contract("c1", "First", "v1")])
    monkeypatch.setattr(
        ask,
        "get_conversation",
        lambda org, cid: ConversationDocument(id="conv-1", organization_id=ORG, contract_id="c1"),
    )

    with pytest.raises(ask.ConversationNotFoundError):
        ask.ask_contract(ORG, None, "anything", conversation_id="conv-1")
