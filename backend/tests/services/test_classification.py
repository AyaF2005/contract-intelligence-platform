import json
from unittest.mock import MagicMock

import pytest
from azure.core import MatchConditions
from azure.cosmos import exceptions

from app.documents.enums import ContractType
from app.services import classification
from app.services.classification import (
    ClassificationError,
    ClassificationResult,
    classify_and_save_contract_type,
    classify_contract,
    save_ai_contract_type,
)

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "11111111-1111-1111-1111-111111111111"


def _model_returns(monkeypatch, answer: str) -> None:
    monkeypatch.setattr(
        classification,
        "get_completion",
        lambda prompt, system_prompt=None: answer,
    )


def _existing_contract(**overrides) -> dict:
    base = {
        "id": CONTRACT_ID,
        "type": "contract",
        "organizationId": ORG,
        "name": "Test Agreement",
        "status": "ready",
        "createdBy": "demo-editor",
        "createdAt": "2024-01-01T00:00:00+00:00",
        "contractType": None,
        "contractTypeSource": None,
        "_etag": '"stale-etag"',
    }
    base.update(overrides)
    return base


def test_classify_contract_maps_a_recognised_type(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"type": "nda"}))

    result = classify_contract("some contract text")

    assert result == ClassificationResult(
        contract_type=ContractType.NDA,
        raw_answer=json.dumps({"type": "nda"}),
    )


def test_classify_contract_is_case_and_spacing_insensitive(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"type": "Service Agreement"}))

    result = classify_contract("x")

    assert result.contract_type == ContractType.SERVICE_AGREEMENT


def test_classify_contract_falls_back_to_other_for_an_unknown_label(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"type": "some made up type"}))

    result = classify_contract("x")

    assert result.contract_type == ContractType.OTHER


def test_classify_contract_parses_json_inside_a_code_fence(monkeypatch):
    _model_returns(monkeypatch, '```json\n{"type": "lease"}\n```')

    assert classify_contract("x").contract_type == ContractType.LEASE


def test_classify_contract_raises_when_the_model_output_is_not_json(monkeypatch):
    _model_returns(monkeypatch, "Sorry, I can't help with that.")

    with pytest.raises(ClassificationError):
        classify_contract("x")


def test_classify_contract_raises_when_the_model_returns_a_json_array(monkeypatch):
    _model_returns(monkeypatch, json.dumps(["nda"]))

    with pytest.raises(ClassificationError):
        classify_contract("x")


def test_classify_contract_raises_when_the_type_field_is_missing(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"confidence": "high"}))

    with pytest.raises(ClassificationError):
        classify_contract("x")


def test_classify_contract_raises_when_the_type_field_is_blank(monkeypatch):
    _model_returns(monkeypatch, json.dumps({"type": "   "}))

    with pytest.raises(ClassificationError):
        classify_contract("x")


def test_classify_contract_sends_the_contract_text_and_a_system_prompt(monkeypatch):
    captured = {}

    def fake_completion(prompt, system_prompt=None):
        captured["prompt"] = prompt
        captured["system_prompt"] = system_prompt
        return json.dumps({"type": "other"})

    monkeypatch.setattr(classification, "get_completion", fake_completion)

    classify_contract("the full contract text here")

    assert "the full contract text here" in captured["prompt"]
    assert captured["system_prompt"] == classification.SYSTEM_PROMPT


def test_classify_contract_bounds_a_very_large_document(monkeypatch):
    """A document larger than the input bound must still produce a request,
    not one that fails outright because it exceeds the model's context
    window."""
    captured = {}

    def fake_completion(prompt, system_prompt=None):
        captured["prompt"] = prompt
        return json.dumps({"type": "other"})

    monkeypatch.setattr(classification, "get_completion", fake_completion)

    huge_text = "A" * (classification._MAX_INPUT_CHARS * 5)
    classify_contract(huge_text)

    # the prompt is bounded, not the full 5x document
    sent_text_length = len(captured["prompt"]) - len(classification._INSTRUCTIONS) - len(
        classification._SEPARATOR
    )
    assert sent_text_length <= classification._MAX_INPUT_CHARS


def test_classify_contract_does_not_truncate_a_document_under_the_bound(monkeypatch):
    captured = {}

    def fake_completion(prompt, system_prompt=None):
        captured["prompt"] = prompt
        return json.dumps({"type": "other"})

    monkeypatch.setattr(classification, "get_completion", fake_completion)

    small_text = "the whole document, well under the bound"
    classify_contract(small_text)

    assert small_text in captured["prompt"]


class TestSaveAiContractType:
    def test_updates_a_tenant_scoped_contract(self, monkeypatch):
        container = MagicMock()
        container.query_items.return_value = [_existing_contract()]
        monkeypatch.setattr(classification, "get_contracts_container", lambda: container)

        updated = save_ai_contract_type(ORG, CONTRACT_ID, ContractType.VENDOR)

        assert updated is True
        kwargs = container.replace_item.call_args.kwargs
        assert kwargs["item"] == CONTRACT_ID
        assert kwargs["body"]["contractType"] == "vendor"
        assert kwargs["body"]["contractTypeSource"] == "ai"

    def test_returns_false_when_the_contract_is_missing(self, monkeypatch):
        container = MagicMock()
        container.query_items.return_value = []
        monkeypatch.setattr(classification, "get_contracts_container", lambda: container)

        updated = save_ai_contract_type(ORG, CONTRACT_ID, ContractType.VENDOR)

        assert updated is False
        container.replace_item.assert_not_called()

    def test_does_not_overwrite_a_manual_correction(self, monkeypatch):
        container = MagicMock()
        container.query_items.return_value = [
            _existing_contract(contractType="lease", contractTypeSource="manual")
        ]
        monkeypatch.setattr(classification, "get_contracts_container", lambda: container)

        updated = save_ai_contract_type(ORG, CONTRACT_ID, ContractType.VENDOR)

        assert updated is False
        container.replace_item.assert_not_called()

    def test_overwrites_a_previous_ai_value(self, monkeypatch):
        container = MagicMock()
        container.query_items.return_value = [
            _existing_contract(contractType="lease", contractTypeSource="ai")
        ]
        monkeypatch.setattr(classification, "get_contracts_container", lambda: container)

        updated = save_ai_contract_type(ORG, CONTRACT_ID, ContractType.VENDOR)

        assert updated is True
        assert container.replace_item.call_args.kwargs["body"]["contractType"] == "vendor"

    def test_write_is_conditioned_on_the_etag_it_read(self, monkeypatch):
        container = MagicMock()
        container.query_items.return_value = [_existing_contract(_etag='"abc123"')]
        monkeypatch.setattr(classification, "get_contracts_container", lambda: container)

        save_ai_contract_type(ORG, CONTRACT_ID, ContractType.VENDOR)

        kwargs = container.replace_item.call_args.kwargs
        assert kwargs["etag"] == '"abc123"'
        assert kwargs["match_condition"] == MatchConditions.IfNotModified

    def test_a_concurrent_write_between_read_and_write_is_not_retried(self, monkeypatch):
        """Simulates a manual correction landing between this function's
        read and its write -- the ETag-conditioned replace must fail
        rather than silently clobbering it, and the failure must not
        propagate."""
        container = MagicMock()
        container.query_items.return_value = [_existing_contract()]
        container.replace_item.side_effect = exceptions.CosmosAccessConditionFailedError(
            message="etag mismatch", response=MagicMock(status_code=412)
        )
        monkeypatch.setattr(classification, "get_contracts_container", lambda: container)

        updated = save_ai_contract_type(ORG, CONTRACT_ID, ContractType.VENDOR)

        assert updated is False


def test_classify_and_save_uses_the_full_text(monkeypatch):
    captured = {}

    def fake_classify(text):
        captured["text"] = text
        return ClassificationResult(contract_type=ContractType.EMPLOYMENT, raw_answer="x")

    saved = {}

    def fake_save(org, contract_id, contract_type):
        saved.update(org=org, contract_id=contract_id, contract_type=contract_type)

    monkeypatch.setattr(classification, "classify_contract", fake_classify)
    monkeypatch.setattr(classification, "save_ai_contract_type", fake_save)

    result = classify_and_save_contract_type(ORG, CONTRACT_ID, "the contract text")

    assert captured["text"] == "the contract text"
    assert result == ContractType.EMPLOYMENT
    assert saved == {
        "org": ORG,
        "contract_id": CONTRACT_ID,
        "contract_type": ContractType.EMPLOYMENT,
    }


def test_classify_and_save_skips_the_model_when_there_is_no_text(monkeypatch):
    called = False

    def fake_classify(text):
        nonlocal called
        called = True
        return ClassificationResult(contract_type=ContractType.OTHER, raw_answer="x")

    saved = MagicMock()
    monkeypatch.setattr(classification, "classify_contract", fake_classify)
    monkeypatch.setattr(classification, "save_ai_contract_type", saved)

    result = classify_and_save_contract_type(ORG, CONTRACT_ID, "   ")

    assert result is None
    assert called is False
    saved.assert_not_called()


def test_classify_and_save_does_not_raise_when_the_model_call_fails(monkeypatch):
    def fake_classify(text):
        raise ClassificationError("bad json")

    saved = MagicMock()
    monkeypatch.setattr(classification, "classify_contract", fake_classify)
    monkeypatch.setattr(classification, "save_ai_contract_type", saved)

    result = classify_and_save_contract_type(ORG, CONTRACT_ID, "some text")

    assert result is None
    saved.assert_not_called()


def test_classify_and_save_does_not_raise_when_the_model_request_fails(monkeypatch):
    def fake_classify(text):
        raise RuntimeError("OpenAI request failed: timeout")

    monkeypatch.setattr(classification, "classify_contract", fake_classify)

    # must not raise -- classification is an enrichment step, not a
    # requirement for the contract to finish processing
    result = classify_and_save_contract_type(ORG, CONTRACT_ID, "some text")

    assert result is None


def test_classify_and_save_does_not_raise_when_persisting_the_result_fails(monkeypatch):
    """A transient Cosmos failure while saving must not fail the whole
    processing job -- the model call already succeeded, that work
    shouldn't be lost to an unrelated storage error either."""

    def fake_classify(text):
        return ClassificationResult(contract_type=ContractType.NDA, raw_answer="x")

    def fake_save(org, contract_id, contract_type):
        raise exceptions.CosmosHttpResponseError(
            message="service unavailable", response=MagicMock(status_code=503)
        )

    monkeypatch.setattr(classification, "classify_contract", fake_classify)
    monkeypatch.setattr(classification, "save_ai_contract_type", fake_save)

    result = classify_and_save_contract_type(ORG, CONTRACT_ID, "some text")

    assert result is None
