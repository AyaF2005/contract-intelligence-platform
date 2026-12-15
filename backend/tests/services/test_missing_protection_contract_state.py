import pytest

from app.documents.enums import ProcessingStatus
from app.services import missing_protections as service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"


def fail_if_ai_is_called(*args, **kwargs):
    raise AssertionError("OpenAI must not be called for this state")


def test_missing_current_version_raises_not_found(
    monkeypatch,
):
    monkeypatch.setattr(
        service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: None,
    )
    monkeypatch.setattr(
        service,
        "get_completion",
        fail_if_ai_is_called,
    )

    with pytest.raises(service.ContractNotFoundError):
        service.identify_missing_protections(
            ORG,
            CONTRACT_ID,
        )


def test_processing_version_raises_not_ready(
    monkeypatch,
):
    version = {
        "id": "version-1",
        "processingStatus": (ProcessingStatus.EXTRACTING.value),
    }
    monkeypatch.setattr(
        service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: version,
    )
    monkeypatch.setattr(
        service,
        "get_completion",
        fail_if_ai_is_called,
    )

    with pytest.raises(service.ContractNotReadyError):
        service.identify_missing_protections(
            ORG,
            CONTRACT_ID,
        )


def test_processed_version_without_chunks_returns_empty(
    monkeypatch,
):
    version = {
        "id": "version-1",
        "processingStatus": (ProcessingStatus.DONE.value),
    }
    monkeypatch.setattr(
        service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: version,
    )
    monkeypatch.setattr(
        service,
        "get_chunks_for_version",
        lambda organization_id, version_id: [],
    )
    monkeypatch.setattr(
        service,
        "get_completion",
        fail_if_ai_is_called,
    )

    result = service.identify_missing_protections(
        ORG,
        CONTRACT_ID,
    )

    assert result.findings == []
