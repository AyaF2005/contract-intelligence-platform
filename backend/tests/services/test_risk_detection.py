import pytest

from app.documents.enums import ProcessingStatus
from app.services import risk_detection as risk_service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"


def a_version() -> dict:
    return {
        "id": "version-1",
        "contractId": CONTRACT_ID,
        "processingStatus": ProcessingStatus.DONE.value,
    }


def configure_contract(
    monkeypatch,
    chunks: list[dict],
) -> None:
    monkeypatch.setattr(
        risk_service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: a_version(),
    )
    monkeypatch.setattr(
        risk_service,
        "get_chunks_for_version",
        lambda organization_id, version_id: chunks,
    )


def test_identifies_risky_language_from_contract_chunks(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": "The supplier shall have unlimited liability.",
            "pageNumber": 2,
            "chunkOrder": 1,
        }
    ]
    configure_contract(monkeypatch, chunks)
    captured = {}

    def fake_completion(prompt, system_prompt=None):
        captured["prompt"] = prompt
        captured["system_prompt"] = system_prompt
        return """
        {
          "findings": [
            {
              "finding_type": "risky_language",
              "category": "Liability",
              "evidence": "The supplier shall have unlimited liability.",
              "chunk_id": "chunk-1",
              "page_number": 99
            }
          ]
        }
        """

    monkeypatch.setattr(
        risk_service,
        "get_completion",
        fake_completion,
    )

    result = risk_service.identify_contract_risks(
        ORG,
        CONTRACT_ID,
    )

    assert len(result.findings) == 1
    assert result.findings[0].finding_type.value == "risky_language"
    assert result.findings[0].category == "Liability"
    assert result.findings[0].chunk_id == "chunk-1"
    assert result.findings[0].page_number == 2
    assert "unlimited liability" in result.findings[0].evidence
    assert "chunk-1" in captured["prompt"]
    assert "unlimited liability" in captured["prompt"]
    assert "Return only valid JSON" in captured["system_prompt"]


def test_discards_finding_with_evidence_not_in_source_chunk(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": "Either party may terminate with 30 days notice.",
            "pageNumber": 4,
            "chunkOrder": 1,
        }
    ]
    configure_contract(monkeypatch, chunks)
    monkeypatch.setattr(
        risk_service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "findings": [
            {
              "finding_type": "risky_language",
              "category": "Termination",
              "evidence": "Either party may terminate immediately.",
              "chunk_id": "chunk-1",
              "page_number": 4
            }
          ]
        }
        """
        ),
    )

    result = risk_service.identify_contract_risks(
        ORG,
        CONTRACT_ID,
    )

    assert result.findings == []


def test_keeps_grounded_findings_when_one_finding_is_invalid(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": ("The supplier shall have unlimited liability. Either party may terminate with 30 days notice."),
            "pageNumber": 3,
            "chunkOrder": 1,
        }
    ]
    configure_contract(monkeypatch, chunks)
    monkeypatch.setattr(
        risk_service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "findings": [
            {
              "finding_type": "risky_language",
              "category": "Liability",
              "evidence": "The supplier has unlimited liability.",
              "chunk_id": "chunk-1",
              "page_number": 3
            },
            {
              "finding_type": "unfair_language",
              "category": "Termination",
              "evidence": "Either party may terminate with 30 days notice.",
              "chunk_id": "chunk-1",
              "page_number": 99
            }
          ]
        }
        """
        ),
    )

    result = risk_service.identify_contract_risks(
        ORG,
        CONTRACT_ID,
    )

    assert len(result.findings) == 1
    assert result.findings[0].category == "Termination"
    assert result.findings[0].evidence == ("Either party may terminate with 30 days notice.")
    assert result.findings[0].chunk_id == "chunk-1"
    assert result.findings[0].page_number == 3


def test_discards_finding_with_unknown_chunk_id(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": "The supplier shall have unlimited liability.",
            "pageNumber": 1,
            "chunkOrder": 1,
        }
    ]
    configure_contract(monkeypatch, chunks)
    monkeypatch.setattr(
        risk_service,
        "get_completion",
        lambda prompt, system_prompt=None: (
            """
        {
          "findings": [
            {
              "finding_type": "risky_language",
              "category": "Liability",
              "evidence": "The supplier shall have unlimited liability.",
              "chunk_id": "invented-chunk",
              "page_number": 1
            }
          ]
        }
        """
        ),
    )

    result = risk_service.identify_contract_risks(
        ORG,
        CONTRACT_ID,
    )

    assert result.findings == []


def test_rejects_invalid_json_from_ai(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": "Some contract language.",
            "pageNumber": 1,
            "chunkOrder": 1,
        }
    ]
    configure_contract(monkeypatch, chunks)
    monkeypatch.setattr(
        risk_service,
        "get_completion",
        lambda prompt, system_prompt=None: "I found a possible risk.",
    )

    with pytest.raises(
        risk_service.InvalidRiskResponseError,
    ):
        risk_service.identify_contract_risks(
            ORG,
            CONTRACT_ID,
        )


def test_batches_long_contract_and_merges_findings(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": "The supplier has unlimited liability.",
            "pageNumber": 1,
            "chunkOrder": 1,
        },
        {
            "id": "chunk-2",
            "text": "Only the supplier may terminate the agreement.",
            "pageNumber": 2,
            "chunkOrder": 2,
        },
    ]
    configure_contract(monkeypatch, chunks)
    monkeypatch.setattr(
        risk_service,
        "MAX_BATCH_CHARACTERS",
        60,
        raising=False,
    )
    prompts = []

    def fake_completion(prompt, system_prompt=None):
        prompts.append(prompt)

        if "chunk-1" in prompt:
            return """
            {
              "findings": [
                {
                  "finding_type": "risky_language",
                  "category": "Liability",
                  "evidence": "The supplier has unlimited liability.",
                  "chunk_id": "chunk-1",
                  "page_number": 1
                }
              ]
            }
            """

        return """
        {
          "findings": [
            {
              "finding_type": "unfair_language",
              "category": "Termination",
              "evidence": "Only the supplier may terminate the agreement.",
              "chunk_id": "chunk-2",
              "page_number": 2
            }
          ]
        }
        """

    monkeypatch.setattr(
        risk_service,
        "get_completion",
        fake_completion,
    )

    result = risk_service.identify_contract_risks(
        ORG,
        CONTRACT_ID,
    )

    assert len(prompts) == 2
    assert "chunk-1" in prompts[0]
    assert "chunk-2" not in prompts[0]
    assert "chunk-2" in prompts[1]
    assert "chunk-1" not in prompts[1]
    assert len(result.findings) == 2
    assert {finding.chunk_id for finding in result.findings} == {
        "chunk-1",
        "chunk-2",
    }
