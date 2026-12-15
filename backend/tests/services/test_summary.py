import json
from unittest.mock import MagicMock

import pytest
from azure.cosmos import exceptions

from app.documents.enums import SummaryFieldKey
from app.documents.shapes import SummaryFieldValue
from app.services import summary
from app.services.summary import (
    SummaryGenerationError,
    SummaryResult,
    build_page_marked_text,
    generate_and_save_summary,
    generate_summary,
    save_summary,
)

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "11111111-1111-1111-1111-111111111111"
VERSION_ID = "22222222-2222-2222-2222-222222222222"

FULL_FIELDS_ANSWER = json.dumps(
    {
        "summary": "This is an NDA between Acme and Beta effective in 2024.",
        "fields": {
            "parties": {"value": "Acme Inc.; Beta LLC", "page": 1},
            "effective_date": {"value": "January 1, 2024", "page": 1},
            "termination_date": {"value": "December 31, 2025", "page": 2},
            "governing_law": {"value": "State of Delaware", "page": 4},
        },
    }
)


def _model_returns(monkeypatch, answer: str) -> None:
    monkeypatch.setattr(
        summary,
        "get_completion",
        lambda prompt, system_prompt=None: answer,
    )


def test_build_page_marked_text_marks_each_page():
    pages = [
        {"pageNumber": 1, "text": "first page text"},
        {"pageNumber": 2, "text": "second page text"},
    ]

    text = build_page_marked_text(pages)

    assert "=== PAGE 1 ===" in text
    assert "first page text" in text
    assert "=== PAGE 2 ===" in text
    assert "second page text" in text
    # page 1's marker comes before page 2's content
    assert text.index("=== PAGE 1 ===") < text.index("=== PAGE 2 ===")


def test_generate_summary_parses_the_summary_text(monkeypatch):
    _model_returns(monkeypatch, FULL_FIELDS_ANSWER)

    result = generate_summary("=== PAGE 1 ===\nsome contract text")

    assert result.summary_text == "This is an NDA between Acme and Beta effective in 2024."


def test_generate_summary_parses_every_field_with_its_page(monkeypatch):
    _model_returns(monkeypatch, FULL_FIELDS_ANSWER)

    result = generate_summary("x")

    by_key = {field.key: field for field in result.fields}
    assert by_key[SummaryFieldKey.PARTIES] == SummaryFieldValue(
        key=SummaryFieldKey.PARTIES, value="Acme Inc.; Beta LLC", page_number=1
    )
    assert by_key[SummaryFieldKey.EFFECTIVE_DATE].value == "January 1, 2024"
    assert by_key[SummaryFieldKey.EFFECTIVE_DATE].page_number == 1
    assert by_key[SummaryFieldKey.TERMINATION_DATE].page_number == 2
    assert by_key[SummaryFieldKey.GOVERNING_LAW].value == "State of Delaware"


def test_generate_summary_always_returns_all_four_fields(monkeypatch):
    _model_returns(monkeypatch, FULL_FIELDS_ANSWER)

    result = generate_summary("x")

    assert {field.key for field in result.fields} == set(SummaryFieldKey)


def test_generate_summary_marks_a_field_missing_when_the_model_says_null(monkeypatch):
    answer = json.dumps(
        {
            "summary": "A short contract.",
            "fields": {
                "parties": {"value": "Acme Inc.", "page": 1},
                "effective_date": None,
                "termination_date": None,
                "governing_law": None,
            },
        }
    )
    _model_returns(monkeypatch, answer)

    result = generate_summary("x")

    by_key = {field.key: field for field in result.fields}
    assert by_key[SummaryFieldKey.EFFECTIVE_DATE] == SummaryFieldValue(
        key=SummaryFieldKey.EFFECTIVE_DATE, value=None, page_number=None
    )


def test_generate_summary_marks_a_field_missing_when_it_is_omitted_entirely(monkeypatch):
    answer = json.dumps(
        {
            "summary": "A short contract.",
            "fields": {"parties": {"value": "Acme Inc.", "page": 1}},
        }
    )
    _model_returns(monkeypatch, answer)

    result = generate_summary("x")

    by_key = {field.key: field for field in result.fields}
    assert by_key[SummaryFieldKey.GOVERNING_LAW].value is None
    assert by_key[SummaryFieldKey.TERMINATION_DATE].value is None


def test_generate_summary_marks_a_field_missing_when_its_value_is_blank(monkeypatch):
    answer = json.dumps(
        {
            "summary": "A short contract.",
            "fields": {
                "parties": {"value": "   ", "page": 1},
                "effective_date": None,
                "termination_date": None,
                "governing_law": None,
            },
        }
    )
    _model_returns(monkeypatch, answer)

    result = generate_summary("x")

    by_key = {field.key: field for field in result.fields}
    assert by_key[SummaryFieldKey.PARTIES].value is None


def test_generate_summary_drops_a_page_number_that_is_not_an_int(monkeypatch):
    answer = json.dumps(
        {
            "summary": "A short contract.",
            "fields": {
                "parties": {"value": "Acme Inc.", "page": "the first page"},
                "effective_date": None,
                "termination_date": None,
                "governing_law": None,
            },
        }
    )
    _model_returns(monkeypatch, answer)

    result = generate_summary("x")

    by_key = {field.key: field for field in result.fields}
    assert by_key[SummaryFieldKey.PARTIES].value == "Acme Inc."
    assert by_key[SummaryFieldKey.PARTIES].page_number is None


def test_generate_summary_parses_json_inside_a_code_fence(monkeypatch):
    _model_returns(monkeypatch, f"```json\n{FULL_FIELDS_ANSWER}\n```")

    result = generate_summary("x")

    assert result.summary_text.startswith("This is an NDA")


def test_generate_summary_raises_when_the_model_output_is_not_json(monkeypatch):
    _model_returns(monkeypatch, "Sorry, I can't help with that.")

    with pytest.raises(SummaryGenerationError):
        generate_summary("x")


def test_generate_summary_raises_when_the_summary_field_is_missing(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"fields": {}}))

    with pytest.raises(SummaryGenerationError):
        generate_summary("x")


def test_generate_summary_raises_when_the_summary_field_is_blank(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"summary": "   ", "fields": {}}))

    with pytest.raises(SummaryGenerationError):
        generate_summary("x")


def test_generate_summary_tolerates_a_missing_fields_object(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"summary": "Just a summary, no fields."}))

    result = generate_summary("x")

    assert result.summary_text == "Just a summary, no fields."
    assert all(field.value is None for field in result.fields)


def test_save_summary_upserts_with_a_deterministic_id(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(summary, "get_chunks_container", lambda: container)

    result = SummaryResult(
        summary_text="A summary.",
        fields=[SummaryFieldValue(key=SummaryFieldKey.PARTIES, value="Acme Inc.", page_number=1)],
    )

    document = save_summary(result, VERSION_ID, CONTRACT_ID, ORG)

    assert document.id == f"{VERSION_ID}-summary"
    saved = container.upsert_item.call_args[0][0]
    assert saved["id"] == f"{VERSION_ID}-summary"
    assert saved["summaryText"] == "A summary."
    assert saved["contractId"] == CONTRACT_ID
    assert saved["versionId"] == VERSION_ID


def test_generate_and_save_uses_the_page_marked_prompt(monkeypatch):
    captured = {}

    def fake_generate(page_marked_text):
        captured["text"] = page_marked_text
        return SummaryResult(summary_text="x", fields=[])

    monkeypatch.setattr(summary, "generate_summary", fake_generate)
    monkeypatch.setattr(summary, "save_summary", MagicMock())

    pages = [{"pageNumber": 1, "text": "the contract text"}]
    generate_and_save_summary(ORG, CONTRACT_ID, VERSION_ID, pages)

    assert "the contract text" in captured["text"]
    assert "=== PAGE 1 ===" in captured["text"]


def test_generate_and_save_returns_none_when_there_are_no_pages(monkeypatch):
    called = MagicMock()
    monkeypatch.setattr(summary, "generate_summary", called)

    result = generate_and_save_summary(ORG, CONTRACT_ID, VERSION_ID, [])

    assert result is None
    called.assert_not_called()


def test_generate_and_save_does_not_raise_when_generation_fails(monkeypatch):
    def fake_generate(page_marked_text):
        raise SummaryGenerationError("bad json")

    save = MagicMock()
    monkeypatch.setattr(summary, "generate_summary", fake_generate)
    monkeypatch.setattr(summary, "save_summary", save)

    result = generate_and_save_summary(
        ORG, CONTRACT_ID, VERSION_ID, [{"pageNumber": 1, "text": "x"}]
    )

    assert result is None
    save.assert_not_called()


def test_generate_and_save_does_not_raise_when_the_model_request_fails(monkeypatch):
    def fake_generate(page_marked_text):
        raise RuntimeError("OpenAI request failed: timeout")

    monkeypatch.setattr(summary, "generate_summary", fake_generate)

    # must not raise -- summary generation is an enrichment step, not a
    # requirement for the contract to finish processing
    result = generate_and_save_summary(
        ORG, CONTRACT_ID, VERSION_ID, [{"pageNumber": 1, "text": "x"}]
    )

    assert result is None


def _stored_summary_item(fields=None, etag='"etag-1"'):
    if fields is None:
        fields = [
            {"key": key.value, "value": None, "pageNumber": None, "editedBy": None, "editedAt": None}
            for key in SummaryFieldKey
        ]
    return {
        "id": f"{VERSION_ID}-summary",
        "organizationId": ORG,
        "versionId": VERSION_ID,
        "contractId": CONTRACT_ID,
        "summaryText": "A summary.",
        "fields": fields,
        "generatedAt": "2024-01-01T00:00:00+00:00",
        "_etag": etag,
    }


def _container_with_batch(monkeypatch, side_effect=None):
    """A fake chunks container whose execute_item_batch either succeeds
    (default) or raises/behaves per side_effect, matching how the real
    edit_summary_field calls it."""
    container = MagicMock()
    if side_effect is not None:
        container.execute_item_batch.side_effect = side_effect
    monkeypatch.setattr(summary, "get_chunks_container", lambda: container)
    return container


def test_edit_summary_field_updates_the_targeted_field(monkeypatch):
    stored = _stored_summary_item()
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: stored)
    container = _container_with_batch(monkeypatch)

    document = summary.edit_summary_field(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.GOVERNING_LAW, "State of Texas", "user-1"
    )

    by_key = {field.key: field for field in document.fields}
    assert by_key[SummaryFieldKey.GOVERNING_LAW].value == "State of Texas"
    assert by_key[SummaryFieldKey.GOVERNING_LAW].edited_by == "user-1"
    assert by_key[SummaryFieldKey.GOVERNING_LAW].edited_at is not None
    container.execute_item_batch.assert_called_once()


def test_edit_summary_field_leaves_other_fields_untouched(monkeypatch):
    fields = [
        {"key": "parties", "value": "Acme Inc.", "pageNumber": 1, "editedBy": None, "editedAt": None},
        {"key": "effective_date", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
        {"key": "termination_date", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
        {"key": "governing_law", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
    ]
    stored = _stored_summary_item(fields)
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: stored)
    _container_with_batch(monkeypatch)

    document = summary.edit_summary_field(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.GOVERNING_LAW, "State of Texas", "user-1"
    )

    by_key = {field.key: field for field in document.fields}
    assert by_key[SummaryFieldKey.PARTIES].value == "Acme Inc."
    assert by_key[SummaryFieldKey.PARTIES].edited_by is None


def test_edit_summary_field_blank_value_clears_it_to_missing(monkeypatch):
    fields = [
        {"key": "parties", "value": "Acme Inc.", "pageNumber": 1, "editedBy": None, "editedAt": None},
        {"key": "effective_date", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
        {"key": "termination_date", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
        {"key": "governing_law", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
    ]
    stored = _stored_summary_item(fields)
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: stored)
    _container_with_batch(monkeypatch)

    document = summary.edit_summary_field(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "   ", "user-1"
    )

    by_key = {field.key: field for field in document.fields}
    assert by_key[SummaryFieldKey.PARTIES].value is None


def test_edit_summary_field_logs_the_edit_with_before_and_after(monkeypatch):
    fields = [
        {"key": "parties", "value": "Acme Inc.", "pageNumber": 1, "editedBy": None, "editedAt": None},
        {"key": "effective_date", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
        {"key": "termination_date", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
        {"key": "governing_law", "value": None, "pageNumber": None, "editedBy": None, "editedAt": None},
    ]
    stored = _stored_summary_item(fields)
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: stored)
    container = _container_with_batch(monkeypatch)

    summary.edit_summary_field(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "Acme Inc.; Beta LLC", "user-2"
    )

    container.execute_item_batch.assert_called_once()
    kwargs = container.execute_item_batch.call_args.kwargs
    assert kwargs["partition_key"] == ORG

    batch_operations = kwargs["batch_operations"]
    assert len(batch_operations) == 2

    replace_op, create_op = batch_operations
    assert replace_op[0] == "replace"
    assert replace_op[1] == stored["id"]
    assert replace_op[3] == {"if_match_etag": stored["_etag"]}

    assert create_op[0] == "create"
    audit_item = create_op[1]
    assert audit_item["fieldKey"] == "parties"
    assert audit_item["previousValue"] == "Acme Inc."
    assert audit_item["newValue"] == "Acme Inc.; Beta LLC"
    assert audit_item["editedBy"] == "user-2"
    assert audit_item["contractId"] == CONTRACT_ID
    assert audit_item["versionId"] == VERSION_ID


def test_edit_summary_field_raises_when_there_is_no_summary_yet(monkeypatch):
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: None)
    container = _container_with_batch(monkeypatch)

    with pytest.raises(summary.SummaryNotFoundError):
        summary.edit_summary_field(
            ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "Acme Inc.", "user-1"
        )

    container.execute_item_batch.assert_not_called()


def test_edit_summary_field_retries_after_a_concurrent_write_wins_the_race(monkeypatch):
    """Simulates another edit landing between this call's read and its
    write -- the ETag-conditioned batch fails once, and the function must
    re-read and retry rather than losing this edit."""
    stored = _stored_summary_item()
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: stored)
    container = _container_with_batch(
        monkeypatch,
        side_effect=[
            exceptions.CosmosAccessConditionFailedError(
                message="etag mismatch", response=MagicMock(status_code=412)
            ),
            None,  # second attempt succeeds
        ],
    )

    document = summary.edit_summary_field(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "Acme Inc.", "user-1"
    )

    assert container.execute_item_batch.call_count == 2
    by_key = {field.key: field for field in document.fields}
    assert by_key[SummaryFieldKey.PARTIES].value == "Acme Inc."


def test_edit_summary_field_gives_up_after_the_retry_limit(monkeypatch):
    """If every attempt loses the race, the function must not retry
    forever or silently drop the edit -- it should surface the conflict."""
    stored = _stored_summary_item()
    monkeypatch.setattr(summary, "get_summary_for_version", lambda org, vid: stored)
    always_conflicts = exceptions.CosmosAccessConditionFailedError(
        message="etag mismatch", response=MagicMock(status_code=412)
    )
    container = _container_with_batch(monkeypatch, side_effect=always_conflicts)

    with pytest.raises(exceptions.CosmosAccessConditionFailedError):
        summary.edit_summary_field(
            ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "Acme Inc.", "user-1"
        )

    assert container.execute_item_batch.call_count == 5
