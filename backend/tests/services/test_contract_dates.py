import json

from app.documents.enums import ContractDateType
from app.services import contract_dates
from app.services.contract_dates import extract_dates, save_contract_dates
from app.services.text_extraction import BoundingBox, ExtractionResult, PageResult, TextBlock

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "contract-1"
VERSION_ID = "version-1"

VALID_AI_RESPONSE = """[
  {"date_type": "start", "found": true, "value": "March 1, 2023", "date": "2023-03-01", "page_number": 1},
  {"date_type": "end", "found": true, "value": "February 28, 2025", "date": "2025-02-28", "page_number": 1},
  {"date_type": "renewal", "found": false, "value": null, "date": null, "page_number": null},
  {"date_type": "notice", "found": true, "value": "60 days before end", "date": null, "page_number": 1}
]"""

def date_response(**overrides):
    rows = []

    for date_type in ("start", "end", "renewal", "notice"):
        row = {
            "date_type": date_type,
            "found": False,
            "value": None,
            "date": None,
            "derived": False,
            "needs_review": False,
            "page_number": None,
        }
        row.update(overrides.get(date_type, {}))
        rows.append(row)

    return json.dumps(rows)

def a_page(page_number: int, text: str) -> PageResult:
    block = TextBlock(text=text, bounding_box=BoundingBox(0, 0, 0, 0), char_start=0, char_end=len(text))
    return PageResult(page_number=page_number, width=612, height=792, blocks=[block])


def an_extraction_result() -> ExtractionResult:
    pages = [a_page(1, "This agreement begins March 1, 2023 and ends February 28, 2025.")]
    return ExtractionResult(text="", page_count=1, language="en", pages=pages)


def test_extract_dates_parses_a_valid_ai_response(monkeypatch):
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: VALID_AI_RESPONSE)

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    start = next(d for d in result if d.date_type == ContractDateType.START)
    assert start.found is True
    assert start.value == "March 1, 2023"
    assert start.id == "version-1-start"

    renewal = next(d for d in result if d.date_type == ContractDateType.RENEWAL)
    assert renewal.found is False


def test_extract_dates_strips_code_fence(monkeypatch):
    fenced = f"```json\n{VALID_AI_RESPONSE}\n```"
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: fenced)

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4


def test_extract_dates_falls_back_when_ai_call_fails(monkeypatch):
    def raise_error(prompt, system_prompt=None):
        raise RuntimeError("OpenAI request failed")

    monkeypatch.setattr(contract_dates, "get_completion", raise_error)

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    assert all(d.found is False for d in result)
    assert {d.date_type for d in result} == set(ContractDateType)


def test_extract_dates_falls_back_when_response_is_not_valid_json(monkeypatch):
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: "not json at all")

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    assert all(d.found is False for d in result)


class FakeContainer:
    def __init__(self):
        self.upserted = []

    def upsert_item(self, item):
        self.upserted.append(item)


def test_save_contract_dates_upserts_every_date(monkeypatch):
    from app.documents.shapes import ContractDateDocument

    fake_container = FakeContainer()
    monkeypatch.setattr(contract_dates, "get_contracts_container", lambda: fake_container)

    dates = [
        ContractDateDocument(
            id=f"{VERSION_ID}-{date_type.value}",
            organization_id=ORG,
            contract_id=CONTRACT_ID,
            version_id=VERSION_ID,
            date_type=date_type,
            found=False,
        )
        for date_type in ContractDateType
    ]

    save_contract_dates(dates, ORG)

    assert len(fake_container.upserted) == 4


def test_extract_dates_falls_back_when_json_has_an_invalid_date_type(monkeypatch):
    bad_response = """[
      {"date_type": "beginning", "found": true, "value": "March 1, 2023", "date": "2023-03-01", "page_number": 1}
    ]"""
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: bad_response)

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    assert all(d.found is False for d in result)


def test_extract_dates_falls_back_when_response_is_missing_date_types(monkeypatch):
    incomplete_response = """[
      {"date_type": "start", "found": true, "value": "March 1, 2023", "date": "2023-03-01", "page_number": 1}
    ]"""
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: incomplete_response)

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    assert all(d.found is False for d in result)


def test_extract_dates_falls_back_when_response_has_duplicate_date_types(monkeypatch):
    duplicate_response = """[
      {"date_type": "start", "found": true, "value": "March 1, 2023", "date": "2023-03-01", "page_number": 1},
      {"date_type": "start", "found": true, "value": "March 1, 2023", "date": "2023-03-01", "page_number": 1},
      {"date_type": "end", "found": true, "value": "Feb 28, 2025", "date": "2025-02-28", "page_number": 1},
      {"date_type": "renewal", "found": false, "value": null, "date": null, "page_number": null}
    ]"""
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: duplicate_response)

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    assert all(d.found is False for d in result)


def test_extract_dates_falls_back_when_response_is_an_empty_list(monkeypatch):
    monkeypatch.setattr(contract_dates, "get_completion", lambda prompt, system_prompt=None: "[]")

    result = extract_dates(ORG, CONTRACT_ID, VERSION_ID, an_extraction_result())

    assert len(result) == 4
    assert all(d.found is False for d in result)

def test_derives_notice_deadline_from_known_end_date(monkeypatch):
    response = date_response(
        end={
            "found": True,
            "value": "February 28, 2027",
            "date": "2027-02-28",
            "page_number": 1,
        },
        notice={
            "found": True,
            "value": "60 days before expiration",
            "needs_review": True,
            "page_number": 1,
        },
    )
    monkeypatch.setattr(
        contract_dates,
        "get_completion",
        lambda prompt, system_prompt=None: response,
    )

    result = extract_dates(
        ORG, CONTRACT_ID, VERSION_ID, an_extraction_result()
    )

    notice = next(
        item for item in result
        if item.date_type == ContractDateType.NOTICE
    )

    assert notice.date.isoformat().startswith("2026-12-30")
    assert notice.derived is True
    assert notice.needs_review is False


def test_derives_automatic_renewal_from_known_end_date(monkeypatch):
    response = date_response(
        end={
            "found": True,
            "value": "February 28, 2027",
            "date": "2027-02-28",
            "page_number": 1,
        },
        renewal={
            "found": True,
            "value": "automatically renews for successive one-year terms",
            "needs_review": True,
            "page_number": 1,
        },
    )
    monkeypatch.setattr(
        contract_dates,
        "get_completion",
        lambda prompt, system_prompt=None: response,
    )

    result = extract_dates(
        ORG, CONTRACT_ID, VERSION_ID, an_extraction_result()
    )

    renewal = next(
        item for item in result
        if item.date_type == ContractDateType.RENEWAL
    )

    assert renewal.date.isoformat().startswith("2027-03-01")
    assert renewal.derived is True
    assert renewal.needs_review is False


def test_relative_notice_without_reference_date_needs_review(monkeypatch):
    response = date_response(
        notice={
            "found": True,
            "value": "60 days written notice",
            "needs_review": True,
            "page_number": 2,
        },
    )
    monkeypatch.setattr(
        contract_dates,
        "get_completion",
        lambda prompt, system_prompt=None: response,
    )

    result = extract_dates(
        ORG, CONTRACT_ID, VERSION_ID, an_extraction_result()
    )

    notice = next(
        item for item in result
        if item.date_type == ContractDateType.NOTICE
    )

    assert notice.date is None
    assert notice.derived is False
    assert notice.needs_review is True


def test_exact_renewal_date_is_not_marked_as_derived(monkeypatch):
    response = date_response(
        renewal={
            "found": True,
            "value": "March 1, 2027",
            "date": "2027-03-01",
            "page_number": 2,
        },
    )
    monkeypatch.setattr(
        contract_dates,
        "get_completion",
        lambda prompt, system_prompt=None: response,
    )

    result = extract_dates(
        ORG, CONTRACT_ID, VERSION_ID, an_extraction_result()
    )

    renewal = next(
        item for item in result
        if item.date_type == ContractDateType.RENEWAL
    )

    assert renewal.date.isoformat().startswith("2027-03-01")
    assert renewal.derived is False
    assert renewal.needs_review is False


def test_ambiguous_optional_extension_is_not_derived(monkeypatch):
    response = date_response(
        end={
            "found": True,
            "value": "February 28, 2027",
            "date": "2027-02-28",
        },
        renewal={
            "found": True,
            "value": "The agreement may be extended for one year",
            "needs_review": True,
        },
    )
    monkeypatch.setattr(
        contract_dates,
        "get_completion",
        lambda prompt, system_prompt=None: response,
    )

    result = extract_dates(
        ORG, CONTRACT_ID, VERSION_ID, an_extraction_result()
    )

    renewal = next(
        item for item in result
        if item.date_type == ContractDateType.RENEWAL
    )

    assert renewal.date is None
    assert renewal.derived is False
    assert renewal.needs_review is True


def test_no_relevant_dates_returns_four_not_found_entries(monkeypatch):
    response = date_response()
    monkeypatch.setattr(
        contract_dates,
        "get_completion",
        lambda prompt, system_prompt=None: response,
    )

    result = extract_dates(
        ORG, CONTRACT_ID, VERSION_ID, an_extraction_result()
    )

    assert len(result) == 4
    assert all(item.found is False for item in result)
    assert all(item.needs_review is False for item in result)