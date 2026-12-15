from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.documents.enums import ContractDateType

DeadlineUrgency = Literal[
    "overdue",
    "due_this_week",
    "next_30_days",
    "later",
    "needs_review",
]


class DeadlineItem(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    contract_id: str
    contract_name: str
    date_type: ContractDateType
    value: str | None = None
    date: datetime | None = None
    derived: bool = False
    needs_review: bool = False
    days_remaining: int | None = None
    page_number: int | None = None
    urgency: DeadlineUrgency
    reminder_flag: bool


class DeadlinesResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    items: list[DeadlineItem]