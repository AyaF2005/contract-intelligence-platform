from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.documents.enums import ContractDateType


class ContractDateCorrection(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    value: str
    date: datetime | None = None


class ContractDateResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    date_type: ContractDateType
    found: bool
    value: str | None = None
    date: datetime | None = None
    derived: bool = False
    needs_review: bool = False
    page_number: int | None = None