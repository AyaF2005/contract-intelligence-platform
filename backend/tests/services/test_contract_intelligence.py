from datetime import datetime, timedelta, timezone

import app.services.contract_intelligence as service


def a_finding(**overrides) -> dict:
    base = {
        "id": "finding-1",
        "category": "Liability",
        "severity": "high",
        "findingType": "risky_language",
        "explanation": "This is why it matters.",
        "status": "open",
    }
    base.update(overrides)
    return base


def a_date(date_type="end", found=True, date=None) -> object:
    from app.documents.enums import ContractDateType
    from app.documents.shapes import ContractDateDocument

    return ContractDateDocument(
        id="date-1",
        organization_id="org-1",
        contract_id="contract-1",
        version_id="version-1",
        date_type=ContractDateType(date_type),
        found=found,
        date=date,
    )


def test_returns_all_none_for_unknown_contract(monkeypatch):
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: None)

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.health_score is None
    assert result.risk_level is None
    assert result.expiry_date is None


def test_no_risk_run_yet_leaves_health_and_risk_none(monkeypatch):
    version = {"id": "version-1", "currentRiskRunId": None}
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_dates_for_version", lambda org, vid: [])

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.health_score is None
    assert result.risk_level is None


def test_highest_open_severity_wins_over_rejected_findings(monkeypatch):
    version = {"id": "version-1", "currentRiskRunId": "run-1"}
    findings = [
        a_finding(id="f1", severity="low", status="open"),
        a_finding(id="f2", severity="high", status="rejected"),
        a_finding(id="f3", severity="medium", status="open"),
    ]
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_risk_findings", lambda *args: findings)
    monkeypatch.setattr(service, "get_dates_for_version", lambda org, vid: [])

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.risk_level.value == "medium"
    assert result.health_score is not None


def test_no_open_findings_gives_none_risk_level(monkeypatch):
    version = {"id": "version-1", "currentRiskRunId": "run-1"}
    findings = [a_finding(id="f1", severity="high", status="rejected")]
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_risk_findings", lambda *args: findings)
    monkeypatch.setattr(service, "get_dates_for_version", lambda org, vid: [])

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.risk_level is None


def test_real_end_date_produces_expiry_days(monkeypatch):
    version = {"id": "version-1", "currentRiskRunId": None}
    future_date = datetime.now(timezone.utc) + timedelta(days=30)
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_dates_for_version", lambda org, vid: [a_date(date=future_date)])

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.expiry_date == future_date
    assert result.expiry_days == 30


def test_past_end_date_gives_negative_expiry_days(monkeypatch):
    version = {"id": "version-1", "currentRiskRunId": None}
    past_date = datetime.now(timezone.utc) - timedelta(days=14)
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_dates_for_version", lambda org, vid: [a_date(date=past_date)])

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.expiry_days == -14


def test_not_found_date_is_ignored(monkeypatch):
    version = {"id": "version-1", "currentRiskRunId": None}
    monkeypatch.setattr(service, "get_current_version_for_contract", lambda org, cid: version)
    monkeypatch.setattr(service, "get_dates_for_version", lambda org, vid: [a_date(found=False, date=None)])

    result = service.get_contract_intelligence_summary("org-1", "contract-1")

    assert result.expiry_date is None
    assert result.expiry_days is None
