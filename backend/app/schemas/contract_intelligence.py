from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.documents.enums import Severity


class ContractIntelligenceSummary(BaseModel):
    """Real, additive per-contract intelligence for the Contracts list page.

    Deliberately its own endpoint rather than a change to the core
    /api/contracts/ list response - every other page depends on that
    endpoint staying exactly as it is.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    contract_id: str
    health_score: int | None = None
    risk_level: Severity | None = None
    expiry_date: datetime | None = None
    # Positive: days until expiry. Negative: days since it expired.
    # None whenever no real end date was ever found for this contract.
    expiry_days: int | None = None


class ContractIntelligenceSummaryResponse(BaseModel):
    items: list[ContractIntelligenceSummary]
    