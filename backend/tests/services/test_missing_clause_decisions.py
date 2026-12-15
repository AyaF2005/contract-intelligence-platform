from datetime import datetime, timezone

import pytest

from app.documents.enums import ClauseCategory, ContractType, DecisionType, FindingStatus
from app.schemas.missing_clauses import MissingClauseDecisionRequest
from app.services import missing_clause_decisions as service

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"
RUN_ID = "run-active"
USER_ID = "user-1"


@pytest.mark.parametrize(
    ("decision", "expected_status"),
    [
        (DecisionType.ACCEPT, FindingStatus.ACCEPTED),
        (DecisionType.REJECT, FindingStatus.REJECTED),
        (DecisionType.OVERRIDE, FindingStatus.OVERRIDDEN),
    ],
)
def test_maps_decision_to_status(monkeypatch, decision, expected_status):
    captured = {}

    def fake_upsert(organization_id, contract_id, version_id, category, status, entry):
        captured.update(
            {
                "organization_id": organization_id,
                "contract_id": contract_id,
                "version_id": version_id,
                "category": category,
                "status": status,
                "entry": entry,
            }
        )
        return {"id": "version-1-missing-liability", "status": status.value}

    monkeypatch.setattr(service, "upsert_decision", fake_upsert)

    is_override = decision == DecisionType.OVERRIDE
    override_value = "Liability capped at Charges paid in the preceding 12 months." if is_override else None
    justification = "Liability exists under 4.6, categorized as Warranty." if is_override else None

    result = service.apply_missing_clause_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        contract_type=ContractType.FRAMEWORK_AGREEMENT,
        category=ClauseCategory.LIABILITY,
        user_id=USER_ID,
        request=MissingClauseDecisionRequest(
            decision=decision,
            override_value=override_value,
            justification=justification,
        ),
    )

    assert result["status"] == expected_status.value
    assert captured["status"] == expected_status
    assert captured["organization_id"] == ORG
    assert captured["contract_id"] == CONTRACT_ID
    assert captured["version_id"] == VERSION_ID
    assert captured["category"] == ClauseCategory.LIABILITY
    assert captured["entry"].override_value == override_value
    assert captured["entry"].justification == justification


def test_records_actor_time_run_and_contract_type(monkeypatch):
    decided_at = datetime(2026, 9, 5, 9, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(service, "utc_now", lambda: decided_at)

    captured = {}

    def fake_upsert(organization_id, contract_id, version_id, category, status, entry):
        captured["entry"] = entry
        return {"id": "version-1-missing-liability"}

    monkeypatch.setattr(service, "upsert_decision", fake_upsert)

    service.apply_missing_clause_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        contract_type=ContractType.FRAMEWORK_AGREEMENT,
        category=ClauseCategory.LIABILITY,
        user_id=USER_ID,
        request=MissingClauseDecisionRequest(decision=DecisionType.REJECT),
    )

    entry = captured["entry"]
    assert entry.decision == DecisionType.REJECT
    assert entry.decided_by == USER_ID
    assert entry.decided_at == decided_at
    # the run/contract-type context this decision was made against -- the
    # "receipt" a later GET compares to detect a stale decision
    assert entry.run_id == RUN_ID
    assert entry.contract_type == ContractType.FRAMEWORK_AGREEMENT


def test_override_carries_value_and_justification_into_the_entry(monkeypatch):
    captured = {}

    def fake_upsert(organization_id, contract_id, version_id, category, status, entry):
        captured["entry"] = entry
        return {"id": "version-1-missing-liability"}

    monkeypatch.setattr(service, "upsert_decision", fake_upsert)

    service.apply_missing_clause_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        contract_type=ContractType.FRAMEWORK_AGREEMENT,
        category=ClauseCategory.LIABILITY,
        user_id=USER_ID,
        request=MissingClauseDecisionRequest(
            decision=DecisionType.OVERRIDE,
            override_value="Liability capped at Charges paid in the preceding 12 months.",
            justification="Liability exists under 4.6, categorized as Warranty.",
        ),
    )

    entry = captured["entry"]
    assert entry.override_value == "Liability capped at Charges paid in the preceding 12 months."
    assert entry.justification == "Liability exists under 4.6, categorized as Warranty."


def test_returns_exactly_what_upsert_decision_returns(monkeypatch):
    stored = {"id": "version-1-missing-liability", "decisions": ["..."]}
    monkeypatch.setattr(
        service,
        "upsert_decision",
        lambda *args, **kwargs: stored,
    )

    result = service.apply_missing_clause_decision(
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_id=VERSION_ID,
        run_id=RUN_ID,
        contract_type=ContractType.NDA,
        category=ClauseCategory.GOVERNING_LAW,
        user_id=USER_ID,
        request=MissingClauseDecisionRequest(decision=DecisionType.ACCEPT),
    )

    assert result is stored
