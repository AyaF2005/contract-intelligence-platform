import pytest

from app.documents.enums import ProcessingStatus
from app.services import risk_detection as risk_service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"


def test_missing_contract_or_version_raises_not_found(
    monkeypatch,
):
    monkeypatch.setattr(
        risk_service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: None,
    )

    with pytest.raises(risk_service.ContractNotFoundError):
        risk_service.identify_contract_risks(
            ORG,
            CONTRACT_ID,
        )


def test_processing_version_raises_not_ready(
    monkeypatch,
):
    monkeypatch.setattr(
        risk_service,
        "get_current_version_for_contract",
        lambda organization_id, contract_id: {
            "id": "version-1",
            "processingStatus": (ProcessingStatus.EXTRACTING.value),
        },
    )

    with pytest.raises(risk_service.ContractNotReadyError):
        risk_service.identify_contract_risks(
            ORG,
            CONTRACT_ID,
        )
