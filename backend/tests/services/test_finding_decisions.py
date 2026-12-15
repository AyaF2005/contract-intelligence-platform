from datetime import datetime, timezone

import pytest

from app.documents.enums import (
    DecisionType,
    FindingStatus,
)
from app.schemas.risk_findings import (
    FindingDecisionRequest,
)
from app.services import finding_decisions as service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
FINDING_ID = "finding-1"
USER_ID = "user-1"


def stored_finding() -> dict:
    return {
        "id": FINDING_ID,
        "type": "risk_finding",
        "organizationId": ORG,
        "contractId": CONTRACT_ID,
        "versionId": "version-1",
        "status": "open",
        "decisions": [],
    }


@pytest.mark.parametrize(
    ("decision", "expected_status"),
    [
        (
            DecisionType.ACCEPT,
            FindingStatus.ACCEPTED,
        ),
        (
            DecisionType.REJECT,
            FindingStatus.REJECTED,
        ),
        (
            DecisionType.OVERRIDE,
            FindingStatus.OVERRIDDEN,
        ),
        (
            DecisionType.REVERT,
            FindingStatus.OPEN,
        ),
    ],
)
def test_maps_decision_to_finding_status(
    monkeypatch,
    decision,
    expected_status,
):
    monkeypatch.setattr(
        service,
        "get_risk_finding",
        lambda organization_id, finding_id: stored_finding(),
    )

    captured = {}

    def fake_update(
        organization_id,
        finding_id,
        status,
        replacement_wording,
        audit_decision,
    ):
        captured.update(
            {
                "organization_id": organization_id,
                "finding_id": finding_id,
                "status": status,
                "replacement_wording": (replacement_wording),
                "audit_decision": audit_decision,
            }
        )
        return {
            **stored_finding(),
            "status": status.value,
        }

    monkeypatch.setattr(
        service,
        "update_finding_decision",
        fake_update,
    )

    replacement = "Either party may terminate with 60 days' notice." if decision == DecisionType.OVERRIDE else None

    result = service.apply_finding_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        finding_id=FINDING_ID,
        user_id=USER_ID,
        request=FindingDecisionRequest(
            decision=decision,
            replacement_wording=replacement,
        ),
    )

    assert result["status"] == expected_status.value
    assert captured["status"] == expected_status
    assert captured["replacement_wording"] == replacement


def test_records_actor_time_and_replacement(
    monkeypatch,
):
    decided_at = datetime(
        2026,
        9,
        1,
        10,
        30,
        tzinfo=timezone.utc,
    )
    monkeypatch.setattr(
        service,
        "utc_now",
        lambda: decided_at,
    )
    monkeypatch.setattr(
        service,
        "get_risk_finding",
        lambda organization_id, finding_id: stored_finding(),
    )

    captured = {}

    def fake_update(
        organization_id,
        finding_id,
        status,
        replacement_wording,
        audit_decision,
    ):
        captured["decision"] = audit_decision
        return stored_finding()

    monkeypatch.setattr(
        service,
        "update_finding_decision",
        fake_update,
    )

    replacement = "Either party may terminate with 60 days' notice."
    service.apply_finding_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        finding_id=FINDING_ID,
        user_id=USER_ID,
        request=FindingDecisionRequest(
            decision=DecisionType.OVERRIDE,
            replacement_wording=replacement,
        ),
    )

    audit = captured["decision"]
    assert audit.decision == DecisionType.OVERRIDE
    assert audit.decided_by == USER_ID
    assert audit.decided_at == decided_at
    assert audit.replacement_wording == replacement


def test_rejects_unknown_finding(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_risk_finding",
        lambda organization_id, finding_id: None,
    )

    with pytest.raises(service.RiskFindingNotFoundError):
        service.apply_finding_decision(
            organization_id=ORG,
            contract_id=CONTRACT_ID,
            finding_id=FINDING_ID,
            user_id=USER_ID,
            request=FindingDecisionRequest(
                decision=DecisionType.ACCEPT,
            ),
        )


def test_rejects_finding_from_another_contract(
    monkeypatch,
):
    finding = stored_finding()
    finding["contractId"] = "another-contract"

    monkeypatch.setattr(
        service,
        "get_risk_finding",
        lambda organization_id, finding_id: finding,
    )

    with pytest.raises(service.RiskFindingNotFoundError):
        service.apply_finding_decision(
            organization_id=ORG,
            contract_id=CONTRACT_ID,
            finding_id=FINDING_ID,
            user_id=USER_ID,
            request=FindingDecisionRequest(
                decision=DecisionType.ACCEPT,
            ),
        )
