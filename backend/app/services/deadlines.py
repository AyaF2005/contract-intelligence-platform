"""
Aggregates contract deadlines across all contracts in an organization,
including resolved deadlines and unresolved rules that need review.
"""

from datetime import datetime, timezone
from typing import Any

from app.data_access.contracts import (
    get_contracts,
    get_current_version_for_contract,
    get_dates_for_version,
)
from app.documents.enums import ContractDateType


def _as_naive_utc(value: datetime) -> datetime:
    """Normalize datetimes so aware and naive values can be compared safely."""
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _classify_urgency(days_remaining: int) -> str:
    if days_remaining < 0:
        return "overdue"
    if days_remaining <= 7:
        return "due_this_week"
    if days_remaining <= 30:
        return "next_30_days"
    return "later"


def get_upcoming_deadlines(
    organization_id: str,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return resolved deadlines and unresolved rules needing review."""

    now = _as_naive_utc(
        now or datetime.now(timezone.utc)
    )

    deadlines: list[dict[str, Any]] = []

    for contract in get_contracts(organization_id):
        version = get_current_version_for_contract(
            organization_id,
            contract["id"],
        )
        if version is None:
            continue

        for date_doc in get_dates_for_version(
            organization_id,
            version["id"],
        ):
            if not date_doc.found:
                continue

            # Start dates are contract metadata, not actionable deadlines.
            if date_doc.date_type == ContractDateType.START:
                continue

            resolved_date = (
                _as_naive_utc(date_doc.date)
                if date_doc.date is not None
                else None
            )

            needs_review = (
                date_doc.needs_review
                or resolved_date is None
            )

            if needs_review:
                urgency = "needs_review"
                days_remaining = None
                reminder_flag = False
            else:
                days_remaining = (
                    resolved_date.date() - now.date()
                ).days
                urgency = _classify_urgency(days_remaining)
                reminder_flag = urgency in (
                    "overdue",
                    "due_this_week",
                )

            deadlines.append({
                "contract_id": contract["id"],
                "contract_name": contract["name"],
                "date_type": date_doc.date_type.value,
                "value": date_doc.value,
                "date": resolved_date,
                "derived": date_doc.derived,
                "needs_review": needs_review,
                "days_remaining": days_remaining,
                "page_number": date_doc.page_number,
                "urgency": urgency,
                "reminder_flag": reminder_flag,
            })

    # Resolved deadlines come first in chronological order.
    # Items requiring review appear afterward.
    deadlines.sort(
        key=lambda item: (
            item["needs_review"],
            item["date"] is None,
            item["date"] or datetime.max,
        )
    )

    return deadlines