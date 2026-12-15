"""
Extracts key contract dates (start, end, renewal, notice) using the
completion client, from the already-extracted page text.
"""

import json
import logging
import re
from datetime import timedelta

from app.core.cosmos import get_contracts_container
from app.core.openai_client import get_completion
from app.documents.enums import ContractDateType
from app.documents.shapes import ContractDateDocument
from app.services.text_extraction import ExtractionResult

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You extract four contract date types:

- start: effective date, commencement date, begins on, effective as of
- end: expiration date, expires on, term ends, end of the initial term
- renewal: renews automatically, successive terms, extension, additional term
- notice: prior written notice, notice before expiration, termination, or
  non-renewal

Use only these date types: start, end, renewal, notice.

Rules:
1. Always return exactly one entry for each of the four date types.
2. Set found=true when an exact date or a relevant relative rule is present.
3. Put an ISO date in "date" only when that exact calendar date is explicitly
   written in the contract.
4. Never calculate, infer, or guess a calendar date.
5. For relative rules such as "60 days before expiration", preserve the rule
   in "value", set "date" to null, and set "needs_review" to true.
6. For automatic-renewal language without an explicit renewal date, preserve
   the renewal rule in "value", set "date" to null, and set "needs_review" to true.
7. Set "derived" to false for every item. Backend code handles derivation.
8. If wording is ambiguous, preserve the wording, do not guess a date, and set
   "needs_review" to true.
9. If the type is not mentioned, set found=false, value=null, date=null,
   derived=false, needs_review=false, and page_number=null.
10. Map expiration or termination of the current term to "end". Do not create
    additional date types.

Respond with ONLY valid JSON in this exact shape:
[
  {
    "date_type": "start",
    "found": true,
    "value": "March 1, 2023",
    "date": "2023-03-01",
    "derived": false,
    "needs_review": false,
    "page_number": 1
  },
  {
    "date_type": "end",
    "found": false,
    "value": null,
    "date": null,
    "derived": false,
    "needs_review": false,
    "page_number": null
  },
  {
    "date_type": "renewal",
    "found": true,
    "value": "automatically renews for successive one-year terms",
    "date": null,
    "derived": false,
    "needs_review": true,
    "page_number": 2
  },
  {
    "date_type": "notice",
    "found": true,
    "value": "60 days before expiration",
    "date": null,
    "derived": false,
    "needs_review": true,
    "page_number": 2
  }
]"""

def _build_prompt(result: ExtractionResult) -> str:
    """One string: every page's text, labeled with its page number."""
    page_texts = []
    for page in result.pages:
        page_text = "\n".join(block.text for block in page.blocks)
        page_texts.append(f"--- Page {page.page_number} ---\n{page_text}")
    return "\n\n".join(page_texts)


def _strip_code_fence(text: str) -> str:
    """Some models wrap JSON in ```json ... ``` even when told not to."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    return text.strip()


EXPECTED_DATE_TYPES = {date_type.value for date_type in ContractDateType}

NOTICE_DAYS_PATTERN = re.compile(
    r"\b(\d+)\s+(?:calendar\s+)?days?\b",
    re.IGNORECASE,
)

AUTOMATIC_RENEWAL_PHRASES = (
    "automatically renew",
    "automatic renewal",
    "shall renew",
    "will renew",
    "renews for successive",
)

RELATIVE_REFERENCE_PHRASES = (
    "before",
    "prior to",
    "in advance of",
)


def _is_relative_to(rule: str, reference_words: tuple[str, ...]) -> bool:
    return (
        any(phrase in rule for phrase in RELATIVE_REFERENCE_PHRASES)
        and any(word in rule for word in reference_words)
    )


def _derive_dates(
    dates: list[ContractDateDocument],
) -> list[ContractDateDocument]:
    """Calculate only simple dates with a known reference date."""

    dates_by_type = {item.date_type: item for item in dates}
    end = dates_by_type[ContractDateType.END]
    renewal = dates_by_type[ContractDateType.RENEWAL]
    notice = dates_by_type[ContractDateType.NOTICE]

    renewal_rule = (renewal.value or "").lower()

    if (
        renewal.found
        and renewal.date is None
        and end.date is not None
        and any(
            phrase in renewal_rule
            for phrase in AUTOMATIC_RENEWAL_PHRASES
        )
    ):
        # The renewed term begins the day after the current term ends.
        renewal.date = end.date + timedelta(days=1)
        renewal.derived = True
        renewal.needs_review = False

    notice_rule = (notice.value or "").lower()
    notice_period = NOTICE_DAYS_PATTERN.search(notice_rule)

    if notice.found and notice.date is None and notice_period:
        reference_date = None

        if _is_relative_to(notice_rule, ("renewal",)):
            reference_date = renewal.date
        elif _is_relative_to(
            notice_rule,
            ("expiration", "expiry", "end", "term ends"),
        ):
            reference_date = end.date

        if reference_date is not None:
            notice.date = reference_date - timedelta(
                days=int(notice_period.group(1))
            )
            notice.derived = True
            notice.needs_review = False
        else:
            notice.needs_review = True

    return dates


def _validate_raw_dates(raw_dates: list) -> None:
    """Raises if the AI's response doesn't have exactly one entry per date type."""
    found_types = [raw.get("date_type") for raw in raw_dates]
    if set(found_types) != EXPECTED_DATE_TYPES or len(found_types) != len(EXPECTED_DATE_TYPES):
        raise ValueError(f"expected exactly one entry per date type, got: {found_types}")


def _not_found_dates(organization_id: str, contract_id: str, version_id: str) -> list[ContractDateDocument]:
    """Fallback used when extraction fails: one 'not found' entry per date type."""
    return [
        ContractDateDocument(
            id=f"{version_id}-{date_type.value}",
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            date_type=date_type,
            found=False,
        )
        for date_type in ContractDateType
    ]


def extract_dates(
    organization_id: str,
    contract_id: str,
    version_id: str,
    result: ExtractionResult,
) -> list[ContractDateDocument]:
    """Ask the AI for key contract dates. Never raises -- falls back to
    'not found' entries so one bad AI call doesn't fail the whole contract."""
    try:
        prompt = _build_prompt(result)
        response = get_completion(prompt, system_prompt=SYSTEM_PROMPT)

        raw_dates = json.loads(_strip_code_fence(response))
        _validate_raw_dates(raw_dates)

        dates = [
            ContractDateDocument(
                id=f"{version_id}-{raw['date_type']}",
                organization_id=organization_id,
                contract_id=contract_id,
                version_id=version_id,
                date_type=ContractDateType(raw["date_type"]),
                found=raw["found"],
                value=raw.get("value"),
                date=raw.get("date"),
                derived=False,
                needs_review=raw.get(
                    "needs_review",
                    raw["found"] and raw.get("date") is None,
                ),
                page_number=raw.get("page_number"),
            )
            for raw in raw_dates
        ]
        return _derive_dates(dates)
    except Exception:
        logger.exception("date extraction failed for version %s", version_id)
        return _not_found_dates(organization_id, contract_id, version_id)

def save_contract_dates(dates: list[ContractDateDocument], organization_id: str) -> None:
    container = get_contracts_container()
    for date in dates:
        container.upsert_item(date.to_item())