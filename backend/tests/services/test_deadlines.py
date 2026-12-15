from datetime import datetime, timedelta

import app.services.deadlines as deadlines_service
from app.documents.enums import ContractDateType
from app.documents.shapes import ContractDateDocument

ORG = "00000000-0000-0000-0000-000000000001"
NOW = datetime(2026, 6, 15, 12, 0, 0)


def a_contract(contract_id="contract-1", name="Test Contract"):
    return {"id": contract_id, "name": name}


def a_date(date_type, date, found=True, page_number=1):
    return ContractDateDocument(
        id=f"version-1-{date_type.value}",
        organization_id=ORG,
        contract_id="contract-1",
        version_id="version-1",
        date_type=date_type,
        found=found,
        date=date,
        page_number=page_number,
    )


def _stub(monkeypatch, dates):
    monkeypatch.setattr(deadlines_service, "get_contracts", lambda org: [a_contract()])
    monkeypatch.setattr(
        deadlines_service, "get_current_version_for_contract",
        lambda org, cid: {"id": "version-1"},
    )
    monkeypatch.setattr(deadlines_service, "get_dates_for_version", lambda org, vid: dates)


def test_a_past_date_is_overdue(monkeypatch):
    _stub(monkeypatch, [a_date(ContractDateType.END, NOW - timedelta(days=1))])

    result = deadlines_service.get_upcoming_deadlines(ORG, now=NOW)

    assert result[0]["urgency"] == "overdue"
    assert result[0]["reminder_flag"] is True


def test_a_date_exactly_seven_days_out_is_due_this_week(monkeypatch):
    # the edge itself -- proves we used <= and not < for the cutoff
    _stub(monkeypatch, [a_date(ContractDateType.END, NOW + timedelta(days=7))])

    result = deadlines_service.get_upcoming_deadlines(ORG, now=NOW)

    assert result[0]["urgency"] == "due_this_week"
    assert result[0]["reminder_flag"] is True


def test_a_date_eight_days_out_is_in_next_30_days(monkeypatch):
    _stub(
        monkeypatch,
        [a_date(ContractDateType.END, NOW + timedelta(days=8))],
    )

    result = deadlines_service.get_upcoming_deadlines(ORG, now=NOW)

    assert result[0]["urgency"] == "next_30_days"
    assert result[0]["days_remaining"] == 8
    assert result[0]["reminder_flag"] is False


def test_a_not_found_date_is_skipped(monkeypatch):
    _stub(monkeypatch, [a_date(ContractDateType.END, NOW, found=False)])

    assert deadlines_service.get_upcoming_deadlines(ORG, now=NOW) == []


def test_an_unresolved_date_is_returned_as_needs_review(monkeypatch):
    unresolved = a_date(ContractDateType.NOTICE, date=None)
    unresolved.value = "60 days before termination"
    unresolved.needs_review = True
    _stub(monkeypatch, [unresolved])

    result = deadlines_service.get_upcoming_deadlines(ORG, now=NOW)

    assert len(result) == 1
    assert result[0]["date"] is None
    assert result[0]["value"] == "60 days before termination"
    assert result[0]["urgency"] == "needs_review"
    assert result[0]["needs_review"] is True
    assert result[0]["days_remaining"] is None
    assert result[0]["reminder_flag"] is False


def test_a_contract_with_no_version_is_skipped(monkeypatch):
    monkeypatch.setattr(deadlines_service, "get_contracts", lambda org: [a_contract()])
    monkeypatch.setattr(
        deadlines_service, "get_current_version_for_contract", lambda org, cid: None,
    )
    monkeypatch.setattr(deadlines_service, "get_dates_for_version", lambda org, vid: [])

    assert deadlines_service.get_upcoming_deadlines(ORG, now=NOW) == []


def test_results_are_sorted_soonest_first(monkeypatch):
    _stub(monkeypatch, [
        a_date(ContractDateType.END, NOW + timedelta(days=30)),
        a_date(ContractDateType.RENEWAL, NOW + timedelta(days=3)),
    ])

    result = deadlines_service.get_upcoming_deadlines(ORG, now=NOW)

    assert [item["date_type"] for item in result] == ["renewal", "end"]


def test_start_dates_are_excluded(monkeypatch):
    _stub(monkeypatch, [a_date(ContractDateType.START, NOW - timedelta(days=100))])

    assert deadlines_service.get_upcoming_deadlines(ORG, now=NOW) == []

def test_a_date_after_30_days_is_later(monkeypatch):
    _stub(
        monkeypatch,
        [a_date(ContractDateType.END, NOW + timedelta(days=31))],
    )

    result = deadlines_service.get_upcoming_deadlines(ORG, now=NOW)

    assert result[0]["urgency"] == "later"
    assert result[0]["days_remaining"] == 31