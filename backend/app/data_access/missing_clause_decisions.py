from typing import Any

from app.core.cosmos import get_chunks_container
from app.documents.enums import ClauseCategory, DocumentType, FindingStatus
from app.documents.shapes import MissingClauseDecision, MissingClauseDecisionDocument


def _decision_id(version_id: str, category: ClauseCategory) -> str:
    """The stable id for one category's decision on one version.

    Deliberately independent of any extraction run_id -- unlike a finding's id
    (``services.missing_clauses.finding_id``), this id never changes across
    re-extraction runs, so a decision survives a run that supersedes the one
    it was made against (Story 204).
    """
    return f"{version_id}-missing-{category.name.lower()}"


def get_decision(
    organization_id: str,
    version_id: str,
    category: ClauseCategory,
) -> dict[str, Any] | None:
    """The stored human decision for one category on one version, if any.

    A pure read. None means no Editor has decided this category yet -- the
    normal "still open" state, not an error.
    """
    container = get_chunks_container()
    rows = list(
        container.query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type = @type AND c.versionId = @versionId "
                "AND c.category = @category"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.MISSING_CLAUSE_DECISION.value},
                {"name": "@versionId", "value": version_id},
                {"name": "@category", "value": category.value},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None


def get_decisions_for_version(
    organization_id: str,
    version_id: str,
) -> list[dict[str, Any]]:
    """Every missing-clause decision ever recorded for this version, by category.

    A pure read. Includes a decision whose category is no longer part of the
    current run's findings -- Story 204 requires that be surfaced as "no
    longer applies", not silently dropped, so this never filters against the
    current run.
    """
    container = get_chunks_container()
    return list(
        container.query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type = @type AND c.versionId = @versionId "
                "ORDER BY c.category"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.MISSING_CLAUSE_DECISION.value},
                {"name": "@versionId", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )


def upsert_decision(
    organization_id: str,
    contract_id: str,
    version_id: str,
    category: ClauseCategory,
    status: FindingStatus,
    entry: MissingClauseDecision,
) -> dict[str, Any]:
    """Create this category's decision document if none exists yet, otherwise
    update its current state and append ``entry`` to its history.

    Never replaces or drops history (Story 204: "a history of decisions is
    retained") -- only the CURRENT status/override/justification/context
    fields are overwritten on an existing document; ``decisions`` only ever
    grows. ``status`` and the "current" fields are taken from ``entry``
    (built by the caller from the just-made decision) so the current-state
    fields and the latest history entry can never disagree.
    """
    container = get_chunks_container()
    existing = get_decision(organization_id, version_id, category)

    if existing is None:
        document = MissingClauseDecisionDocument(
            id=_decision_id(version_id, category),
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            category=category,
            status=status,
            override_value=entry.override_value,
            justification=entry.justification,
            decided_run_id=entry.run_id,
            decided_contract_type=entry.contract_type,
            decisions=[entry],
        )
    else:
        document = MissingClauseDecisionDocument.model_validate(existing)
        document.status = status
        document.override_value = entry.override_value
        document.justification = entry.justification
        document.decided_run_id = entry.run_id
        document.decided_contract_type = entry.contract_type
        document.decisions.append(entry)

    return container.upsert_item(document.to_item())
