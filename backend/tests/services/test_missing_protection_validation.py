import pytest

from app.documents.enums import ProcessingStatus
from app.services import missing_protections as service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"

CHUNKS = [
    {
        "id": "chunk-1",
        "text": ("Either party may terminate with 30 days written notice."),
        "pageNumber": 1,
        "chunkOrder": 1,
    }
]


def a_version() -> dict:
    return {
        "id": "version-1",
        "contractId": CONTRACT_ID,
        "processingStatus": (ProcessingStatus.DONE.value),
    }


def stub_contract_data(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: a_version(),
    )
    monkeypatch.setattr(
        service,
        "get_chunks_for_version",
        lambda organization_id, version_id: CHUNKS,
    )


def test_discards_evidence_not_found_in_source_chunk(
    monkeypatch,
):
    stub_contract_data(monkeypatch)

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        if system_prompt == service.BATCH_SYSTEM_PROMPT:
            return """
            {
              "context_summary":
                "A services agreement.",
              "protections": [
                {
                  "protection_id":
                    "termination_rights",
                  "category":
                    "Termination Rights",
                  "evidence":
                    "Either party may terminate immediately.",
                  "chunk_id": "chunk-1"
                }
              ]
            }
            """

        return '{"findings": []}'

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    result = service.identify_missing_protections(
        ORG,
        CONTRACT_ID,
    )

    assert result.findings == []


def test_rejects_invalid_json_from_reduce_stage(
    monkeypatch,
):
    stub_contract_data(monkeypatch)

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        if system_prompt == service.BATCH_SYSTEM_PROMPT:
            return """
            {
              "context_summary":
                "A services agreement.",
              "protections": [
                {
                  "protection_id":
                    "termination_rights",
                  "category":
                    "Termination Rights",
                  "evidence":
                    "Either party may terminate with 30 days written notice.",
                  "chunk_id": "chunk-1"
                }
              ]
            }
            """

        return "The contract may be missing governing law."

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    with pytest.raises(service.InvalidProtectionResponseError):
        service.identify_missing_protections(
            ORG,
            CONTRACT_ID,
        )


def test_discards_protection_already_present(
    monkeypatch,
):
    stub_contract_data(monkeypatch)

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        if system_prompt == service.BATCH_SYSTEM_PROMPT:
            return """
            {
              "context_summary":
                "A services agreement.",
              "protections": [
                {
                  "protection_id":
                    "termination_rights",
                  "category":
                    "Termination Rights",
                  "evidence":
                    "Either party may terminate with 30 days written notice.",
                  "chunk_id": "chunk-1"
                }
              ]
            }
            """

        return """
        {
          "findings": [
            {
              "finding_type":
                "missing_protection",
              "protection_id":
                "termination_rights",
              "category":
                "Termination Clause"
            }
          ]
        }
        """

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    result = service.identify_missing_protections(
        ORG,
        CONTRACT_ID,
    )

    assert result.findings == []
