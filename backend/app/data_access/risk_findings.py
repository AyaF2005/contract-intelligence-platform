from datetime import datetime
from typing import Any

from pydantic_core import (
    to_jsonable_python,
)

from app.core.cosmos import (
    get_contracts_container,
)
from app.documents.enums import (
    DocumentType,
    FindingStatus,
)
from app.documents.shapes import (
    FindingDecision,
    RiskFindingDocument,
)


def save_risk_analysis_run(
    organization_id: str,
    version_id: str,
    run_id: str,
    findings: list[RiskFindingDocument],
    completed_at: datetime,
) -> None:
    """Store a complete run, then atomically make it current."""

    container = get_contracts_container()

    for finding in findings:
        if finding.organization_id != organization_id or finding.version_id != version_id or finding.run_id != run_id:
            raise ValueError("Finding does not belong to this risk-analysis run")

        container.upsert_item(finding.to_item())

    container.patch_item(
        item=version_id,
        partition_key=organization_id,
        patch_operations=[
            {
                "op": "set",
                "path": "/currentRiskRunId",
                "value": run_id,
            },
            {
                "op": "set",
                "path": ("/riskAnalysisCompletedAt"),
                "value": to_jsonable_python(completed_at),
            },
        ],
    )


def get_risk_findings(
    organization_id: str,
    contract_id: str,
    version_id: str,
    run_id: str,
) -> list[dict[str, Any]]:
    """Return findings from one committed run."""

    container = get_contracts_container()

    return list(
        container.query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type = @type "
                "AND c.contractId = @contractId "
                "AND c.versionId = @versionId "
                "AND c.runId = @runId "
                "ORDER BY c.findingOrder"
            ),
            parameters=[
                {
                    "name": "@type",
                    "value": (DocumentType.RISK_FINDING.value),
                },
                {
                    "name": "@contractId",
                    "value": contract_id,
                },
                {
                    "name": "@versionId",
                    "value": version_id,
                },
                {
                    "name": "@runId",
                    "value": run_id,
                },
            ],
            partition_key=organization_id,
        )
    )


def get_risk_findings_for_runs(
    organization_id: str,
    run_ids: list[str],
) -> list[dict[str, Any]]:
    """Findings from several committed runs at once, for counting across contracts."""
    if not run_ids:
        return []

    return list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND ARRAY_CONTAINS(@runIds, c.runId)"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.RISK_FINDING.value},
                {"name": "@runIds", "value": run_ids},
            ],
            partition_key=organization_id,
        )
    )


def get_all_risk_findings_for_version(
    organization_id: str,
    contract_id: str,
    version_id: str,
) -> list[dict[str, Any]]:
    """Return findings from every analysis run for score history."""

    container = get_contracts_container()

    return list(
        container.query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type = @type "
                "AND c.contractId = @contractId "
                "AND c.versionId = @versionId "
                "ORDER BY c.createdAt DESC"
            ),
            parameters=[
                {
                    "name": "@type",
                    "value": (DocumentType.RISK_FINDING.value),
                },
                {
                    "name": "@contractId",
                    "value": contract_id,
                },
                {
                    "name": "@versionId",
                    "value": version_id,
                },
            ],
            partition_key=organization_id,
        )
    )


def get_risk_finding(
    organization_id: str,
    finding_id: str,
) -> dict[str, Any] | None:
    container = get_contracts_container()

    rows = list(
        container.query_items(
            query=("SELECT * FROM c WHERE c.type = @type AND c.id = @findingId"),
            parameters=[
                {
                    "name": "@type",
                    "value": (DocumentType.RISK_FINDING.value),
                },
                {
                    "name": "@findingId",
                    "value": finding_id,
                },
            ],
            partition_key=organization_id,
        )
    )

    return rows[0] if rows else None


def update_finding_decision(
    organization_id: str,
    finding_id: str,
    status: FindingStatus,
    replacement_wording: str | None,
    decision: FindingDecision,
) -> dict[str, Any]:
    """Atomically update state and append an audit entry."""

    container = get_contracts_container()

    return container.patch_item(
        item=finding_id,
        partition_key=organization_id,
        patch_operations=[
            {
                "op": "set",
                "path": "/status",
                "value": status.value,
            },
            {
                "op": "set",
                "path": ("/replacementWording"),
                "value": replacement_wording,
            },
            {
                "op": "add",
                "path": "/decisions/-",
                "value": (
                    decision.model_dump(
                        mode="json",
                        by_alias=True,
                    )
                ),
            },
        ],
    )
