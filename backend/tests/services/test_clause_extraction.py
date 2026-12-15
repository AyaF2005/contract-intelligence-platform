import json
from dataclasses import replace
from unittest.mock import MagicMock

import pytest

from app.documents.enums import CategorizationStatus, ClauseCategory
from app.services import clause_extraction
from app.services.clause_categorization import CategorizationResult
from app.services.clause_extraction import (
    ClauseExtractionError,
    DegenerateExtractionError,
    ExtractedClause,
    extract_and_save_clauses,
    extract_clauses,
    save_clauses,
)

ORG = "00000000-0000-0000-0000-000000000001"

# the contract document extract_and_save_clauses now takes -- its contractType
# is set by the classification stage of processing, not here. Tests that care
# about a specific type pass ``_contract("nda")``.
_CONTRACT = {"id": "contract-1", "contractType": "other"}


def _contract(contract_type: str | None = "other") -> dict:
    return {"id": "contract-1", "contractType": contract_type}


def _categorization(categories, status=CategorizationStatus.SUCCESS):
    """A stub ``categorize_clauses`` returning fixed categories and status."""
    return lambda clauses: CategorizationResult(list(categories), status)


@pytest.fixture(autouse=True)
def _stub_categorization(monkeypatch):
    """No test here should reach the real categorizer or the model. Tests that
    care about categories set their own return value or side effect."""
    monkeypatch.setattr(
        clause_extraction,
        "categorize_clauses",
        lambda clauses: CategorizationResult(
            [ClauseCategory.OTHER for _ in clauses], CategorizationStatus.SUCCESS
        ),
    )


def _model_returns(monkeypatch, answer: str) -> None:
    monkeypatch.setattr(
        clause_extraction,
        "get_completion",
        lambda prompt, system_prompt=None: answer,
    )


def test_extract_clauses_keeps_text_and_raw_label_verbatim(monkeypatch):
    _model_returns(
        monkeypatch,
        json.dumps(
            [
                {
                    "type": "Governing Law & Jurisdiction",
                    "text": "This Agreement is governed by the laws of England.",
                },
                {
                    "type": "Termination for Convenience",
                    "text": "Either party may terminate on 30 days notice.",
                },
            ]
        ),
    )

    clauses = extract_clauses("some contract text")

    assert clauses == [
        ExtractedClause(
            raw_type="Governing Law & Jurisdiction",
            text="This Agreement is governed by the laws of England.",
        ),
        ExtractedClause(
            raw_type="Termination for Convenience",
            text="Either party may terminate on 30 days notice.",
        ),
    ]


def test_extract_clauses_stores_the_raw_label_without_trimming_whitespace(monkeypatch):
    _model_returns(
        monkeypatch,
        json.dumps([{"type": "  Termination \n", "text": "Either party may terminate."}]),
    )

    clauses = extract_clauses("x")

    # surrounding whitespace is only used to reject a blank label, never trimmed off
    assert clauses == [
        ExtractedClause(raw_type="  Termination \n", text="Either party may terminate.")
    ]


def test_extract_clauses_parses_json_inside_a_code_fence(monkeypatch):
    _model_returns(
        monkeypatch,
        '```json\n[{"type": "Confidentiality", "text": "Keep it secret."}]\n```',
    )

    assert extract_clauses("x") == [
        ExtractedClause(raw_type="Confidentiality", text="Keep it secret.")
    ]


def test_extract_clauses_skips_items_missing_type_or_text(monkeypatch):
    _model_returns(
        monkeypatch,
        json.dumps(
            [
                {"type": "Confidentiality", "text": "Keep it secret."},
                {"type": "Indemnification"},
                {"text": "no type here"},
                {"type": "   ", "text": "blank type"},
            ]
        ),
    )

    assert extract_clauses("x") == [
        ExtractedClause(raw_type="Confidentiality", text="Keep it secret.")
    ]


def test_extract_clauses_handles_an_empty_list(monkeypatch):
    _model_returns(monkeypatch, "[]")

    assert extract_clauses("x") == []


def test_extract_clauses_raises_when_the_model_output_is_not_json(monkeypatch):
    _model_returns(monkeypatch, "Sorry, I can't help with that.")

    with pytest.raises(ClauseExtractionError):
        extract_clauses("x")


def test_extract_clauses_raises_when_the_model_returns_a_json_object(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"type": "Confidentiality", "text": "x"}))

    with pytest.raises(ClauseExtractionError):
        extract_clauses("x")


def test_extract_clauses_sends_the_contract_text_and_a_system_prompt(monkeypatch):
    captured = {}

    def fake_completion(prompt, system_prompt=None):
        captured["prompt"] = prompt
        captured["system_prompt"] = system_prompt
        return "[]"

    monkeypatch.setattr(clause_extraction, "get_completion", fake_completion)

    extract_clauses("the full contract text here")

    assert "the full contract text here" in captured["prompt"]
    assert captured["system_prompt"] == clause_extraction.SYSTEM_PROMPT


def test_the_prompt_defines_the_clause_boundary_policy():
    # the boundary rules must stay in the prompt, or the model picks clause
    # boundaries afresh every run (one fixture varied 9..36 clauses without them)
    system = clause_extraction.SYSTEM_PROMPT.lower()
    assert "independently identifiable" in system
    assert "top-level numbered" in system            # rule 2
    assert "stay inside that parent clause" in system  # rule 3
    assert "its own heading" in system                 # rule 4
    # ordering + no split/merge
    assert "order they appear in the document" in system
    assert "never merge two neighbouring provisions" in system
    assert "in document order" in clause_extraction._INSTRUCTIONS.lower()


def test_the_prompt_still_asks_for_a_json_array_of_type_and_text():
    # the response contract is unchanged by Problems 1 and 2
    instructions = clause_extraction._INSTRUCTIONS.lower()
    assert "json array" in instructions
    assert '"type"' in instructions
    assert '"text"' in instructions
    assert "return []" in instructions


def test_the_label_rule_is_the_exact_source_heading():
    # Problem 2: use the heading verbatim, invent a label only when there is none
    instructions = clause_extraction._INSTRUCTIONS.lower()
    assert "copied exactly as it appears" in instructions
    assert "do not reword, shorten, normalize" in instructions
    assert "only when the clause has no heading" in instructions
    # the old drift-guaranteeing instruction is gone
    assert "in your own words" not in instructions


def test_save_clauses_is_additive_and_never_deletes(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: container)

    save_clauses(
        [
            ExtractedClause(raw_type="Termination", text="Clause one."),
            ExtractedClause(raw_type="Confidentiality", text="Clause two."),
        ],
        version_id="version-1",
        organization_id="org-1",
        run_id="run-a",
    )

    # a run only ever upserts its own documents -- it must not delete anything
    container.delete_item.assert_not_called()
    assert container.upsert_item.call_count == 2


def test_save_clauses_writes_run_scoped_documents(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: container)

    save_clauses(
        [
            ExtractedClause(
                raw_type="Termination",
                text="Clause one.",
                category=ClauseCategory.TERMINATION,
            ),
            ExtractedClause(raw_type="Confidentiality", text="Clause two."),
        ],
        version_id="version-1",
        organization_id="org-1",
        run_id="run-a",
    )

    saved = [call.args[0] for call in container.upsert_item.call_args_list]
    assert [item["id"] for item in saved] == [
        "version-1-run-a-clause-0",
        "version-1-run-a-clause-1",
    ]
    assert saved[0]["type"] == "clause"
    assert saved[0]["organizationId"] == "org-1"
    assert saved[0]["versionId"] == "version-1"
    assert saved[0]["runId"] == "run-a"
    assert saved[0]["clauseOrder"] == 0
    assert saved[0]["rawType"] == "Termination"
    # raw_type and category are stored side by side; category is the enum value
    assert saved[0]["category"] == "Termination"
    assert saved[0]["text"] == "Clause one."
    # a clause with no category is still stored, as null
    assert saved[1]["category"] is None
    container.create_item.assert_not_called()


def _stub_storage(monkeypatch):
    """Replace the storage side-effects of extract_and_save_clauses with spies.

    Returns (saved, marked, cleaned) recorders.
    """
    saved: dict = {}
    marked: dict = {}
    cleaned: dict = {}

    def fake_save(clauses, version_id, organization_id, run_id):
        saved.update(
            clauses=clauses,
            version_id=version_id,
            organization_id=organization_id,
            run_id=run_id,
        )

    def fake_mark(version, run_id, categorization_status):
        marked.update(
            version=version,
            run_id=run_id,
            categorization_status=categorization_status,
        )

    def fake_cleanup(organization_id, version_id, current_run_id):
        cleaned.update(
            organization_id=organization_id,
            version_id=version_id,
            current_run_id=current_run_id,
        )

    monkeypatch.setattr(clause_extraction, "save_clauses", fake_save)
    monkeypatch.setattr(clause_extraction, "save_findings", lambda findings: None)
    monkeypatch.setattr(clause_extraction, "_mark_extraction_complete", fake_mark)
    monkeypatch.setattr(clause_extraction, "_cleanup_superseded_runs", fake_cleanup)
    # Page resolution reads stored pages from Cosmos; stub it to a passthrough
    # so these tests don't touch storage. Tests that care set their own.
    monkeypatch.setattr(
        clause_extraction, "locate_clauses", lambda clauses, version_id, org: clauses
    )
    return saved, marked, cleaned


def test_extract_and_save_clauses_uses_the_version_full_text(monkeypatch):
    captured = {}

    def fake_extract(text):
        captured["text"] = text
        return [ExtractedClause(raw_type="Confidentiality", text="Secret.")]

    monkeypatch.setattr(clause_extraction, "extract_clauses", fake_extract)
    saved, marked, cleaned = _stub_storage(monkeypatch)

    version = {"id": "version-1", "versionNumber": 1, "fullText": "the contract text"}
    result = extract_and_save_clauses(ORG, version, _CONTRACT)

    assert captured["text"] == "the contract text"
    assert saved["version_id"] == "version-1"
    assert saved["organization_id"] == ORG
    assert [clause.raw_type for clause in result] == ["Confidentiality"]
    # the same run id flows storage -> commit -> cleanup
    assert marked["version"] == version
    assert saved["run_id"] == marked["run_id"] == cleaned["current_run_id"]


def test_extract_and_save_clauses_skips_the_model_when_there_is_no_text(monkeypatch):
    called = False

    def fake_extract(text):
        nonlocal called
        called = True
        return []

    monkeypatch.setattr(clause_extraction, "extract_clauses", fake_extract)
    saved, marked, _ = _stub_storage(monkeypatch)

    result = extract_and_save_clauses(
        ORG, {"id": "version-1", "versionNumber": 1, "fullText": "   "}, _CONTRACT
    )

    assert result == []
    assert called is False
    # an empty run is still stored and still committed
    assert saved["clauses"] == []
    assert marked["run_id"] == saved["run_id"]


_FULL_VERSION = {
    "id": "version-1",
    "type": "version",
    "organizationId": ORG,
    "contractId": "contract-1",
    "versionNumber": 1,
    "fileName": "a.pdf",
    "filePath": f"{ORG}/contract-1/version-1/a.pdf",
    "uploadedBy": "user-1",
    "fullText": "the contract text",
}


def test_zero_clause_run_still_records_completion(monkeypatch):
    """Model returns [] -> nothing stored, but the version is still committed.

    Walks the real extract_clauses / save_clauses / _mark_extraction_complete
    path; only the model call and the Cosmos containers are mocked.
    """
    _model_returns(monkeypatch, "[]")
    chunks = MagicMock()
    contracts = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: chunks)
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: contracts)
    monkeypatch.setattr(clause_extraction, "_cleanup_superseded_runs", lambda *a: None)

    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    # the model genuinely produced nothing, so no clause documents are written
    assert result == []
    chunks.upsert_item.assert_not_called()

    # ...but the run is still committed on the version document
    (item,) = contracts.upsert_item.call_args.args
    assert item["id"] == "version-1"
    assert item["clauseExtractionCompletedAt"] is not None
    assert item["currentClauseRunId"] is not None


def test_extract_and_save_clauses_commits_and_cleans_up_in_order(monkeypatch):
    events: list[str] = []
    monkeypatch.setattr(clause_extraction, "extract_clauses", lambda text: [])
    monkeypatch.setattr(
        clause_extraction, "save_clauses", lambda *a, **k: events.append("save")
    )
    monkeypatch.setattr(
        clause_extraction,
        "_mark_extraction_complete",
        lambda version, run_id, categorization_status: events.append("commit"),
    )
    monkeypatch.setattr(
        clause_extraction,
        "_cleanup_superseded_runs",
        lambda *a: events.append("cleanup"),
    )

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    # clauses are fully written before the version is pointed at the run,
    # and cleanup only runs once that commit has happened
    assert events == ["save", "commit", "cleanup"]


def test_extract_and_save_clauses_locates_pages_before_categorization(monkeypatch):
    events: list[str] = []

    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="Termination", text="Either party...")],
    )
    saved, _, _ = _stub_storage(monkeypatch)

    def fake_locate(clauses, version_id, org):
        events.append("locate")
        # page resolution depends only on clause text -- it runs before any
        # category has been attached
        assert all(clause.category is None for clause in clauses)
        return [replace(clause, page_number=7) for clause in clauses]

    def fake_categorize(clauses):
        events.append("categorize")
        return CategorizationResult(
            [ClauseCategory.TERMINATION for _ in clauses], CategorizationStatus.SUCCESS
        )

    monkeypatch.setattr(clause_extraction, "locate_clauses", fake_locate)
    monkeypatch.setattr(clause_extraction, "categorize_clauses", fake_categorize)

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    assert events == ["locate", "categorize"]
    # the resolved page rode through categorization to storage, untouched
    assert [clause.page_number for clause in saved["clauses"]] == [7]
    assert [clause.category for clause in saved["clauses"]] == [ClauseCategory.TERMINATION]


def test_extract_and_save_clauses_does_not_commit_when_saving_fails(monkeypatch):
    committed = []
    cleaned = []

    def failing_save(*args, **kwargs):
        raise RuntimeError("cosmos is down")

    monkeypatch.setattr(clause_extraction, "extract_clauses", lambda text: [])
    monkeypatch.setattr(clause_extraction, "save_clauses", failing_save)
    monkeypatch.setattr(
        clause_extraction, "_mark_extraction_complete", lambda *a: committed.append(a)
    )
    monkeypatch.setattr(
        clause_extraction, "_cleanup_superseded_runs", lambda *a: cleaned.append(a)
    )

    with pytest.raises(RuntimeError):
        extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    assert committed == []
    assert cleaned == []


def test_cleanup_failure_does_not_fail_extraction(monkeypatch):
    _model_returns(monkeypatch, "[]")
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: MagicMock())
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: MagicMock())

    def boom(*args, **kwargs):
        raise RuntimeError("sweep failed")

    monkeypatch.setattr(clause_extraction, "delete_superseded_clause_runs", boom)

    # the run still succeeds even though cleanup blew up
    assert extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT) == []


def test_two_runs_write_disjoint_document_sets(monkeypatch):
    """Concurrent re-runs cannot leave a mixed set: each run's clause documents
    live under a distinct id namespace and no run deletes another's."""
    container = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: container)
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: MagicMock())
    monkeypatch.setattr(clause_extraction, "_cleanup_superseded_runs", lambda *a: None)

    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [
            ExtractedClause(raw_type="A", text="a"),
            ExtractedClause(raw_type="B", text="b"),
        ],
    )
    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)
    run_one_ids = {c.args[0]["id"] for c in container.upsert_item.call_args_list}

    container.reset_mock()
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="C", text="c")],
    )
    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)
    run_two_ids = {c.args[0]["id"] for c in container.upsert_item.call_args_list}

    assert run_one_ids.isdisjoint(run_two_ids)
    container.delete_item.assert_not_called()


# --- categorization is wired in between extraction and saving (US 200) --------


def _stub_containers(monkeypatch):
    chunks = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: chunks)
    # clause docs and finding docs both land in the chunks container
    monkeypatch.setattr(
        "app.services.missing_clauses.get_chunks_container", lambda: chunks
    )
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: MagicMock())
    monkeypatch.setattr(clause_extraction, "_cleanup_superseded_runs", lambda *a: None)
    return chunks


def test_each_clause_is_categorized_before_it_is_saved(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [
            ExtractedClause(raw_type="Ending the deal", text="either party may terminate"),
            ExtractedClause(raw_type="Secrecy", text="keep it confidential"),
        ],
    )
    monkeypatch.setattr(
        clause_extraction,
        "categorize_clauses",
        _categorization([ClauseCategory.TERMINATION, ClauseCategory.CONFIDENTIALITY]),
    )

    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    # the returned clauses carry the category, raw_type untouched
    assert [(c.raw_type, c.category) for c in result] == [
        ("Ending the deal", ClauseCategory.TERMINATION),
        ("Secrecy", ClauseCategory.CONFIDENTIALITY),
    ]
    # and it is persisted on each stored document
    saved = [call.args[0] for call in chunks.upsert_item.call_args_list]
    assert [item["category"] for item in saved] == ["Termination", "Confidentiality"]
    assert [item["rawType"] for item in saved] == ["Ending the deal", "Secrecy"]


def test_categorization_is_given_the_extracted_clauses(monkeypatch):
    _stub_containers(monkeypatch)
    extracted = [ExtractedClause(raw_type="Odd label", text="odd text")]
    monkeypatch.setattr(clause_extraction, "extract_clauses", lambda text: list(extracted))

    seen = {}

    def fake_categorize(clauses):
        seen["clauses"] = clauses
        return CategorizationResult(
            [ClauseCategory.OTHER for _ in clauses], CategorizationStatus.SUCCESS
        )

    monkeypatch.setattr(clause_extraction, "categorize_clauses", fake_categorize)

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    assert [(c.raw_type, c.text) for c in seen["clauses"]] == [("Odd label", "odd text")]


def test_a_categorization_failure_still_saves_the_clauses_as_other(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="A", text="a"), ExtractedClause(raw_type="B", text="b")],
    )

    def boom(clauses):
        raise RuntimeError("categorizer exploded")

    monkeypatch.setattr(clause_extraction, "categorize_clauses", boom)

    # extraction must not fail because categorization did
    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    assert [c.category for c in result] == [ClauseCategory.OTHER, ClauseCategory.OTHER]
    saved = [call.args[0] for call in chunks.upsert_item.call_args_list]
    assert [item["category"] for item in saved] == ["Other", "Other"]


def test_a_short_categorization_result_never_drops_a_clause(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="A", text="a"), ExtractedClause(raw_type="B", text="b")],
    )
    # a buggy categorizer returns fewer entries than clauses
    monkeypatch.setattr(
        clause_extraction, "categorize_clauses", _categorization([ClauseCategory.WARRANTY])
    )

    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    assert [c.category for c in result] == [ClauseCategory.WARRANTY, ClauseCategory.OTHER]
    assert chunks.upsert_item.call_count == 2


def test_no_clauses_means_categorization_is_skipped(monkeypatch):
    _stub_containers(monkeypatch)
    monkeypatch.setattr(clause_extraction, "extract_clauses", lambda text: [])

    def fail(clauses):
        raise AssertionError("categorize_clauses must not be called for an empty run")

    monkeypatch.setattr(clause_extraction, "categorize_clauses", fail)

    assert extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT) == []


# --- Problem 9: a substantial contract that extracts to one clause is degenerate


_LONG_TEXT = "This Agreement is made between the parties on the date below. " * 200
_LONG_VERSION = {**_FULL_VERSION, "fullText": _LONG_TEXT}


def test_a_long_contract_that_extracts_to_one_clause_is_retried_then_fails(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    contracts = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: contracts)
    calls = []

    def one_clause(text):
        calls.append(text)
        return [ExtractedClause(raw_type="Whole Document", text="everything, in one block")]

    monkeypatch.setattr(clause_extraction, "extract_clauses", one_clause)

    with pytest.raises(DegenerateExtractionError):
        extract_and_save_clauses(ORG, dict(_LONG_VERSION), _CONTRACT)

    assert len(calls) == 2  # tried once, retried once
    # nothing was committed: no clauses, no findings, no version update
    chunks.upsert_item.assert_not_called()
    contracts.upsert_item.assert_not_called()


def test_a_degenerate_first_extraction_that_recovers_on_retry_commits_the_good_run(
    monkeypatch,
):
    chunks = _stub_containers(monkeypatch)
    results = iter(
        [
            [ExtractedClause(raw_type="Whole Document", text="one block")],
            [
                ExtractedClause(raw_type="1 Interpretation", text="a"),
                ExtractedClause(raw_type="2 Confidentiality", text="b"),
            ],
        ]
    )
    monkeypatch.setattr(clause_extraction, "extract_clauses", lambda text: next(results))

    result = extract_and_save_clauses(ORG, dict(_LONG_VERSION), _CONTRACT)

    assert [c.raw_type for c in result] == ["1 Interpretation", "2 Confidentiality"]
    assert chunks.upsert_item.call_count == 2


def test_a_short_contract_with_a_single_clause_is_not_treated_as_degenerate(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    calls = []

    def one_clause(text):
        calls.append(text)
        return [ExtractedClause(raw_type="Sole Provision", text="the whole short note")]

    monkeypatch.setattr(clause_extraction, "extract_clauses", one_clause)

    # _FULL_VERSION.fullText is ~17 chars -- well under the degenerate threshold
    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    assert [c.raw_type for c in result] == ["Sole Provision"]
    assert len(calls) == 1  # not retried
    assert chunks.upsert_item.call_count == 1


def test_looks_degenerate_thresholds():
    long = "x" * clause_extraction._DEGENERATE_MIN_CHARS
    short = "x" * (clause_extraction._DEGENERATE_MIN_CHARS - 1)
    one = [ExtractedClause(raw_type="A", text="a")]
    two = [ExtractedClause(raw_type="A", text="a"), ExtractedClause(raw_type="B", text="b")]

    assert clause_extraction._looks_degenerate(long, [])
    assert clause_extraction._looks_degenerate(long, one)
    assert not clause_extraction._looks_degenerate(long, two)
    assert not clause_extraction._looks_degenerate(short, one)
    assert not clause_extraction._looks_degenerate(short, [])


# --- contract type comes from the contract document, not classified here -----


def test_missing_clause_detection_uses_the_contract_document_type(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="Confidentiality", text="secret")],
    )
    monkeypatch.setattr(
        clause_extraction,
        "categorize_clauses",
        _categorization([ClauseCategory.CONFIDENTIALITY]),
    )

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    # NDA expects Confidentiality + Governing Law; only Governing Law is missing
    _, findings = _items_by_type(chunks)
    assert [f["category"] for f in findings] == ["Governing Law"]
    assert findings[0]["contractType"] == "nda"


def test_an_unknown_or_missing_contract_type_yields_no_findings(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="Confidentiality", text="secret")],
    )

    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract(None))

    assert [c.raw_type for c in result] == ["Confidentiality"]
    _, findings = _items_by_type(chunks)
    assert findings == []


def test_the_version_document_no_longer_carries_a_contract_type(monkeypatch):
    contracts = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: MagicMock())
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: contracts)
    monkeypatch.setattr(clause_extraction, "_cleanup_superseded_runs", lambda *a: None)
    monkeypatch.setattr(clause_extraction, "extract_clauses", lambda text: [])

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    (item,) = contracts.upsert_item.call_args.args
    assert "contractType" not in item


# --- missing-clause findings are written under the clause run id (US 203) -----


def _items_by_type(container):
    items = [call.args[0] for call in container.upsert_item.call_args_list]
    return (
        [item for item in items if item["type"] == "clause"],
        [item for item in items if item["type"] == "missing_clause_finding"],
    )


def _nda_run(monkeypatch, categories):
    """Wire a run whose clauses carry ``categories`` and stub the model. Callers
    pass ``_contract("nda")`` to ``extract_and_save_clauses``."""
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [
            ExtractedClause(raw_type=f"clause {i}", text="t") for i in range(len(categories))
        ],
    )
    monkeypatch.setattr(
        clause_extraction, "categorize_clauses", _categorization(categories)
    )
    return chunks


def test_findings_share_the_clause_run_id_and_carry_the_durable_context(monkeypatch):
    chunks = _nda_run(monkeypatch, [ClauseCategory.CONFIDENTIALITY])

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    clauses, findings = _items_by_type(chunks)
    assert [c["rawType"] for c in clauses] == ["clause 0"]
    # NDA expects Confidentiality + Governing Law; only Governing Law is missing
    assert [f["category"] for f in findings] == ["Governing Law"]
    run_ids = {c["runId"] for c in clauses} | {f["runId"] for f in findings}
    assert len(run_ids) == 1
    finding = findings[0]
    assert finding["id"] == f"version-1-{finding['runId']}-missing-governing_law"
    assert finding["status"] == "open"
    assert finding["findingType"] == "missing_clause"
    assert finding["contractType"] == "nda"
    assert finding["contractId"] == "contract-1"


def test_no_findings_are_written_when_every_expected_category_is_present(monkeypatch):
    chunks = _nda_run(
        monkeypatch,
        [ClauseCategory.CONFIDENTIALITY, ClauseCategory.GOVERNING_LAW],
    )

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    _, findings = _items_by_type(chunks)
    assert findings == []


def test_multiple_missing_categories_produce_multiple_findings(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="Engagement", text="t")],
    )
    monkeypatch.setattr(
        clause_extraction,
        "categorize_clauses",
        _categorization([ClauseCategory.EMPLOYMENT_TERMS]),
    )

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("employment"))

    _, findings = _items_by_type(chunks)
    assert [f["category"] for f in findings] == ["Compensation", "Leave"]


def test_a_second_run_writes_findings_under_a_new_run_id(monkeypatch):
    chunks = _nda_run(monkeypatch, [ClauseCategory.CONFIDENTIALITY])

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))
    _, first = _items_by_type(chunks)
    chunks.reset_mock()
    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))
    _, second = _items_by_type(chunks)

    assert first and second
    assert {f["id"] for f in first}.isdisjoint({f["id"] for f in second})
    # a run only upserts its own documents, never deletes another's
    chunks.delete_item.assert_not_called()


def test_other_contract_type_writes_no_findings(monkeypatch):
    chunks = _stub_containers(monkeypatch)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="Whatever", text="t")],
    )
    monkeypatch.setattr(
        clause_extraction, "categorize_clauses", _categorization([ClauseCategory.OTHER])
    )

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("other"))

    _, findings = _items_by_type(chunks)
    assert findings == []


def test_zero_clause_run_writes_no_findings(monkeypatch):
    chunks = _nda_run(monkeypatch, [])

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    clauses, findings = _items_by_type(chunks)
    assert clauses == []
    assert findings == []


def test_a_detection_failure_does_not_fail_the_run(monkeypatch):
    chunks = _nda_run(monkeypatch, [ClauseCategory.CONFIDENTIALITY])

    def boom(*args, **kwargs):
        raise RuntimeError("detector exploded")

    monkeypatch.setattr(clause_extraction, "build_findings", boom)

    result = extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    # the run still succeeds and the clauses are still stored
    assert [c.raw_type for c in result] == ["clause 0"]
    clauses, findings = _items_by_type(chunks)
    assert [c["rawType"] for c in clauses] == ["clause 0"]
    assert findings == []


def test_a_failed_categorization_skips_missing_clause_detection(monkeypatch):
    # an NDA with clauses present, but categorization comes back FAILED
    chunks = _stub_containers(monkeypatch)
    contracts = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: contracts)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="Secrecy", text="keep it quiet")],
    )
    monkeypatch.setattr(
        clause_extraction,
        "categorize_clauses",
        _categorization([ClauseCategory.OTHER], status=CategorizationStatus.FAILED),
    )

    def fail(*args, **kwargs):
        raise AssertionError("missing-clause detection must be skipped on FAILED")

    monkeypatch.setattr(clause_extraction, "build_findings", fail)

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _contract("nda"))

    # the clauses are still stored, but no missing-clause findings were computed
    clauses, findings = _items_by_type(chunks)
    assert [c["rawType"] for c in clauses] == ["Secrecy"]
    assert findings == []
    # and the version records why: categorization was unavailable
    (item,) = contracts.upsert_item.call_args.args
    assert item["categorizationStatus"] == "failed"


def test_mark_extraction_complete_commits_the_run_on_the_version(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: container)

    clause_extraction._mark_extraction_complete(
        dict(_FULL_VERSION), "run-xyz", CategorizationStatus.SUCCESS
    )

    (item,) = container.upsert_item.call_args.args
    assert item["id"] == "version-1"
    assert item["currentClauseRunId"] == "run-xyz"
    assert item["clauseExtractionCompletedAt"] is not None
    assert "contractType" not in item
    assert item["categorizationStatus"] == "success"


def test_a_failed_categorization_is_recorded_on_the_version(monkeypatch):
    contracts = MagicMock()
    monkeypatch.setattr(clause_extraction, "get_chunks_container", lambda: MagicMock())
    monkeypatch.setattr(
        "app.services.missing_clauses.get_chunks_container", lambda: MagicMock()
    )
    monkeypatch.setattr(clause_extraction, "get_contracts_container", lambda: contracts)
    monkeypatch.setattr(clause_extraction, "_cleanup_superseded_runs", lambda *a: None)
    monkeypatch.setattr(
        clause_extraction,
        "extract_clauses",
        lambda text: [ExtractedClause(raw_type="A", text="a")],
    )

    def boom(clauses):
        raise RuntimeError("categorizer exploded")

    monkeypatch.setattr(clause_extraction, "categorize_clauses", boom)

    extract_and_save_clauses(ORG, dict(_FULL_VERSION), _CONTRACT)

    (item,) = contracts.upsert_item.call_args.args
    assert item["categorizationStatus"] == "failed"


def test_cleanup_superseded_runs_spares_current_and_recent(monkeypatch):
    captured = {}

    def fake_delete(organization_id, version_id, current_run_id, created_before):
        captured.update(
            organization_id=organization_id,
            version_id=version_id,
            current_run_id=current_run_id,
            created_before=created_before,
        )
        return 3

    monkeypatch.setattr(clause_extraction, "delete_superseded_clause_runs", fake_delete)

    clause_extraction._cleanup_superseded_runs(ORG, "version-1", "run-current")

    assert captured["current_run_id"] == "run-current"
    # the cutoff is a real timestamp roughly a grace period in the past
    assert captured["created_before"].endswith("Z")
