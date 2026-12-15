from typing import Any

from app.core.cosmos import get_chunks_container
from app.documents.enums import DocumentType


def get_clauses_for_run(
    organization_id: str,
    version_id: str,
    run_id: str,
) -> list[dict[str, Any]]:
    """Every stored clause of one extraction run, ordered by clauseOrder.

    A pure read: it never calls the model and never deletes or replaces
    stored clauses. Callers pass the version's ``current_clause_run_id`` so
    an in-progress or superseded run is never observed.
    """
    container = get_chunks_container()
    return list(
        container.query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type = @type AND c.versionId = @versionId "
                "AND c.runId = @runId "
                "ORDER BY c.clauseOrder"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.CLAUSE.value},
                {"name": "@versionId", "value": version_id},
                {"name": "@runId", "value": run_id},
            ],
            partition_key=organization_id,
        )
    )


def get_missing_clause_findings_for_run(
    organization_id: str,
    version_id: str,
    run_id: str,
) -> list[dict[str, Any]]:
    """Every stored missing-clause finding of one extraction run, by category.

    A pure read: it never deletes or replaces stored findings. Callers pass the
    version's ``current_clause_run_id`` so an in-progress or superseded run's
    findings are never observed.
    """
    container = get_chunks_container()
    return list(
        container.query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type = @type AND c.versionId = @versionId "
                "AND c.runId = @runId "
                "ORDER BY c.category"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.MISSING_CLAUSE_FINDING.value},
                {"name": "@versionId", "value": version_id},
                {"name": "@runId", "value": run_id},
            ],
            partition_key=organization_id,
        )
    )


def get_clauses_for_runs(
    organization_id: str,
    run_ids: list[str],
) -> list[dict[str, Any]]:
    """Clauses from several committed runs at once, for counting across contracts."""
    if not run_ids:
        return []

    return list(
        get_chunks_container().query_items(
            query=(
                "SELECT c.versionId, c.rawType, c.category, c.text FROM c "
                "WHERE c.type = @type AND ARRAY_CONTAINS(@runIds, c.runId)"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.CLAUSE.value},
                {"name": "@runIds", "value": run_ids},
            ],
            partition_key=organization_id,
        )
    )


def delete_superseded_clause_runs(
    organization_id: str,
    version_id: str,
    current_run_id: str,
    created_before: str,
) -> int:
    """Delete a superseded run's clause AND missing-clause-finding documents.

    Returns the count. Only touches documents that are BOTH not part of
    ``current_run_id`` AND older than ``created_before`` (an ISO-8601
    timestamp). The run check spares the current run's clauses and findings;
    the age check keeps a concurrent run that has written its documents but not
    yet committed its ``current_clause_run_id`` from being swept.
    """
    container = get_chunks_container()
    rows = list(
        container.query_items(
            query=(
                "SELECT c.id FROM c "
                "WHERE c.type IN (@clauseType, @findingType) "
                "AND c.versionId = @versionId "
                "AND c.runId != @currentRunId AND c.createdAt < @createdBefore"
            ),
            parameters=[
                {"name": "@clauseType", "value": DocumentType.CLAUSE.value},
                {
                    "name": "@findingType",
                    "value": DocumentType.MISSING_CLAUSE_FINDING.value,
                },
                {"name": "@versionId", "value": version_id},
                {"name": "@currentRunId", "value": current_run_id},
                {"name": "@createdBefore", "value": created_before},
            ],
            partition_key=organization_id,
        )
    )
    for row in rows:
        container.delete_item(item=row["id"], partition_key=organization_id)
    return len(rows)
