from app.documents.enums import ProcessingStatus
from app.services import missing_protections as service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"


def a_version() -> dict:
    return {
        "id": "version-1",
        "contractId": CONTRACT_ID,
        "processingStatus": ProcessingStatus.DONE.value,
    }


def stub_contract_data(
    monkeypatch,
    chunks,
):
    monkeypatch.setattr(
        service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: a_version(),
    )
    monkeypatch.setattr(
        service,
        "get_chunks_for_version",
        lambda organization_id, version_id: chunks,
    )


def test_aggregates_contract_before_finding_missing(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": ("Total liability is capped at fees paid in the previous 12 months."),
            "pageNumber": 1,
            "chunkOrder": 1,
        },
        {
            "id": "chunk-2",
            "text": ("Either party may terminate with 30 days written notice."),
            "pageNumber": 2,
            "chunkOrder": 2,
        },
    ]
    stub_contract_data(monkeypatch, chunks)
    monkeypatch.setattr(
        service,
        "MAX_BATCH_CHARACTERS",
        80,
    )
    prompts = []

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        prompts.append(prompt)

        if "chunk-1" in prompt:
            return """
            {
              "context_summary":
                "Commercial services agreement.",
              "protections": [
                {
                  "protection_id": "liability_cap",
                  "category": "Liability Cap",
                  "evidence":
                    "Total liability is capped at fees paid in the previous 12 months.",
                  "chunk_id": "chunk-1"
                }
              ]
            }
            """

        if "chunk-2" in prompt:
            return """
            {
              "context_summary":
                "Agreement with bilateral termination rights.",
              "protections": [
                {
                  "protection_id": "termination_rights",
                  "category": "Termination Rights",
                  "evidence":
                    "Either party may terminate with 30 days written notice.",
                  "chunk_id": "chunk-2"
                }
              ]
            }
            """

        return """
        {
          "findings": [
            {
              "finding_type": "missing_protection",
              "protection_id": "governing_law",
              "category": "Governing Law"
            },
            {
              "finding_type": "missing_protection",
              "protection_id": "dispute_resolution",
              "category": "Dispute Resolution"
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

    assert len(prompts) == 3
    assert "chunk-1" in prompts[0]
    assert "chunk-2" not in prompts[0]
    assert "chunk-2" in prompts[1]
    assert "chunk-1" not in prompts[1]

    final_prompt = prompts[2]

    assert "Commercial services agreement" in final_prompt
    assert "bilateral termination rights" in final_prompt
    assert "liability_cap" in final_prompt
    assert "termination_rights" in final_prompt
    assert {finding.protection_id.value for finding in result.findings} == {
        "governing_law",
        "dispute_resolution",
    }


def test_hierarchically_reduces_large_context_payload(
    monkeypatch,
):
    chunks = [
        {
            "id": f"chunk-{index}",
            "text": f"Contract clause number {index}.",
            "pageNumber": index,
            "chunkOrder": index,
        }
        for index in range(1, 7)
    ]
    stub_contract_data(monkeypatch, chunks)
    monkeypatch.setattr(
        service,
        "MAX_BATCH_CHARACTERS",
        40,
    )
    monkeypatch.setattr(
        service,
        "MAX_REDUCE_CHARACTERS",
        450,
        raising=False,
    )
    reduction_prompts = []
    final_prompts = []

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        if system_prompt == service.BATCH_SYSTEM_PROMPT:
            chunk_id = next(chunk["id"] for chunk in chunks if chunk["id"] in prompt)

            return f"""
            {{
              "context_summary":
                "Detailed context for {chunk_id}. {"x" * 100}",
              "protections": []
            }}
            """

        if system_prompt == service.CONTEXT_REDUCTION_SYSTEM_PROMPT:
            reduction_prompts.append(prompt)
            assert len(prompt) <= 450

            return """
            {
              "context_summary":
                "Consolidated contract context."
            }
            """

        final_prompts.append(prompt)
        assert len(prompt) <= 450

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

    assert reduction_prompts
    assert len(final_prompts) == 1
    assert result.findings == []


def test_discards_ungrounded_present_protection(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": ("Total liability is capped at fees paid in the previous 12 months."),
            "pageNumber": 1,
            "chunkOrder": 1,
        }
    ]
    final_prompts = []

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        if system_prompt == service.BATCH_SYSTEM_PROMPT:
            return """
            {
              "context_summary":
                "Commercial services agreement.",
              "protections": [
                {
                  "protection_id": "liability_cap",
                  "category": "Liability Cap",
                  "evidence":
                    "Total liability is capped at fees paid in the previous 12 months.",
                  "chunk_id": "chunk-1"
                },
                {
                  "protection_id": "data_protection",
                  "category": "Data Protection",
                  "evidence":
                    "The supplier shall protect all personal data.",
                  "chunk_id": "chunk-1"
                }
              ]
            }
            """

        final_prompts.append(prompt)

        return '{"findings": []}'

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    result = service.identify_missing_protections_in_chunks(chunks)

    assert result.findings == []
    assert len(final_prompts) == 1
    assert "liability_cap" in final_prompts[0]
    assert "data_protection" not in final_prompts[0]


def test_keeps_valid_missing_finding_when_one_conflicts(
    monkeypatch,
):
    chunks = [
        {
            "id": "chunk-1",
            "text": ("Total liability is capped at fees paid in the previous 12 months."),
            "pageNumber": 1,
            "chunkOrder": 1,
        }
    ]

    def fake_completion(
        prompt,
        system_prompt=None,
    ):
        if system_prompt == service.BATCH_SYSTEM_PROMPT:
            return """
            {
              "context_summary":
                "Commercial services agreement.",
              "protections": [
                {
                  "protection_id": "liability_cap",
                  "category": "Liability Cap",
                  "evidence":
                    "Total liability is capped at fees paid in the previous 12 months.",
                  "chunk_id": "chunk-1"
                }
              ]
            }
            """

        return """
        {
          "findings": [
            {
              "finding_type": "missing_protection",
              "protection_id": "liability_cap",
              "category": "Liability Cap"
            },
            {
              "finding_type": "missing_protection",
              "protection_id": "governing_law",
              "category": "Governing Law"
            }
          ]
        }
        """

    monkeypatch.setattr(
        service,
        "get_completion",
        fake_completion,
    )

    result = service.identify_missing_protections_in_chunks(chunks)

    assert len(result.findings) == 1
    assert result.findings[0].protection_id.value == "governing_law"


def test_empty_chunk_input_returns_empty_without_ai(
    monkeypatch,
):
    def unexpected_completion(
        prompt,
        system_prompt=None,
    ):
        raise AssertionError("AI must not be called without chunks")

    monkeypatch.setattr(
        service,
        "get_completion",
        unexpected_completion,
    )

    result = service.identify_missing_protections_in_chunks([])

    assert result.findings == []


def test_contract_without_chunks_returns_empty_without_ai(
    monkeypatch,
):
    stub_contract_data(
        monkeypatch,
        chunks=[],
    )

    def unexpected_completion(
        prompt,
        system_prompt=None,
    ):
        raise AssertionError("AI must not be called without chunks")

    monkeypatch.setattr(
        service,
        "get_completion",
        unexpected_completion,
    )

    result = service.identify_missing_protections(
        ORG,
        CONTRACT_ID,
    )

    assert result.findings == []
