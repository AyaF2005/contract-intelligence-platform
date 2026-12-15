from datetime import datetime, timezone
from typing import Any

from app.data_access.contracts import get_current_version_for_contract, get_dates_for_version
from app.data_access.risk_findings import get_risk_findings
from app.documents.enums import ContractDateType, FindingStatus, Severity
from app.schemas.contract_intelligence import ContractIntelligenceSummary
from app.services.health_score import calculate_run_health

SEVERITY_RANK = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2}


def _highest_open_severity(findings: list[dict[str, Any]]) -> Severity | None:
    open_findings = [f for f in findings if f.get("status", FindingStatus.OPEN.value) == FindingStatus.OPEN.value]
    if not open_findings:
        return None
    return max((Severity(f["severity"]) for f in open_findings), key=lambda s: SEVERITY_RANK[s])


def _expiry_days(end_date: datetime) -> int:
    now = datetime.now(timezone.utc)
    if end_date.tzinfo is None:
        end_date = end_date.replace(tzinfo=timezone.utc)
    return (end_date.date() - now.date()).days


def get_contract_intelligence_summary(organization_id: str, contract_id: str) -> ContractIntelligenceSummary:
    """Real per-contract intelligence for one contract - health score and
    highest open-risk severity from the current risk run, and days to/since
    the real extracted end date, if one was ever found. Every field is
    None when the real data behind it doesn't exist yet, never guessed."""
    version = get_current_version_for_contract(organization_id, contract_id)
    if version is None:
        return ContractIntelligenceSummary(contract_id=contract_id)

    health_score: int | None = None
    risk_level: Severity | None = None
    current_run_id = version.get("currentRiskRunId")
    if current_run_id:
        findings = get_risk_findings(organization_id, contract_id, version["id"], current_run_id)
        health_score = calculate_run_health(findings).score
        risk_level = _highest_open_severity(findings)

    expiry_date: datetime | None = None
    expiry_days: int | None = None
    dates = get_dates_for_version(organization_id, version["id"])
    end_date_entry = next(
        (d for d in dates if d.date_type == ContractDateType.END and d.found and d.date is not None), None
    )
    if end_date_entry is not None and end_date_entry.date is not None:
        expiry_date = end_date_entry.date
        expiry_days = _expiry_days(end_date_entry.date)

    return ContractIntelligenceSummary(
        contract_id=contract_id,
        health_score=health_score,
        risk_level=risk_level,
        expiry_date=expiry_date,
        expiry_days=expiry_days,
    )
