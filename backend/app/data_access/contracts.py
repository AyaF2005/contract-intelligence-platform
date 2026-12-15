import logging
from datetime import datetime
from typing import Any

from azure.core import MatchConditions
from azure.cosmos import exceptions

from app.core.cosmos import get_chunks_container, get_contracts_container
from app.documents.enums import ContractStatus, ContractType, ContractTypeSource, DocumentType
from app.documents.shapes import (
    ContractDateDocument,
    ContractDeletionAuditDocument,
    ContractDocument,
    JobDocument,
    VersionDocument,
)

SORTABLE_FIELDS = {
    "name": "c.name",
    "uploaded_date": "c.createdAt",
    "status": "c.status",
    "contract_type": "c.contractType",
}

logger = logging.getLogger(__name__)


def get_contracts(organization_id: str) -> list[dict[str, Any]]:
    return list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type ORDER BY c.createdAt DESC",
            parameters=[{"name": "@type", "value": DocumentType.CONTRACT.value}],
            partition_key=organization_id,
        )
    )


def get_contract_names(organization_id: str, contract_ids: list[str]) -> dict[str, str]:
    """Names for just the contracts asked about, keyed by id."""
    if not contract_ids:
        return {}

    rows = get_contracts_container().query_items(
        query=(
            "SELECT c.id, c.name FROM c WHERE c.type = @type "
            "AND ARRAY_CONTAINS(@ids, c.id)"
        ),
        parameters=[
            {"name": "@type", "value": DocumentType.CONTRACT.value},
            {"name": "@ids", "value": contract_ids},
        ],
        partition_key=organization_id,
    )
    return {row["id"]: row["name"] for row in rows}


def get_contract_by_id(
    organization_id: str,
    contract_id: str,
) -> dict[str, Any] | None:
    rows = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.CONTRACT.value},
                {"name": "@id", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None
def set_contract_status(
    organization_id: str,
    contract_id: str,
    status: ContractStatus,
) -> bool:
    """Update one tenant-scoped contract status."""
    item = get_contract_by_id(
        organization_id,
        contract_id,
    )
    if item is None:
        return False

    contract = ContractDocument.model_validate(item)
    contract.status = status

    get_contracts_container().upsert_item(
        contract.to_item()
    )
    return True


def get_contract_date(
    organization_id: str,
    version_id: str,
    date_type: str,
) -> ContractDateDocument | None:
    date_id = f"{version_id}-{date_type}"
    rows = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.CONTRACT_DATE.value},
                {"name": "@id", "value": date_id},
            ],
            partition_key=organization_id,
        )
    )
    return ContractDateDocument.model_validate(rows[0]) if rows else None


def get_dates_for_version(
    organization_id: str,
    version_id: str,
) -> list[ContractDateDocument]:
    rows = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.versionId = @version_id",
            parameters=[
                {"name": "@type", "value": DocumentType.CONTRACT_DATE.value},
                {"name": "@version_id", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )
    return [ContractDateDocument.model_validate(row) for row in rows]


def update_contract_date(
    organization_id: str,
    version_id: str,
    date_type: str,
    value: str,
    date: datetime | None,
) -> ContractDateDocument | None:
    date_doc = get_contract_date(organization_id, version_id, date_type)
    if date_doc is None:
        return None

    date_doc.value = value
    date_doc.date = date
    date_doc.found = True
    date_doc.derived = False
    date_doc.needs_review = date is None

    get_contracts_container().upsert_item(date_doc.to_item())
    return date_doc


def set_contract_type(
    organization_id: str,
    contract_id: str,
    contract_type: ContractType,
    source: ContractTypeSource,
) -> bool:
    """Update one tenant-scoped contract's type and who set it.

    Used by the manual-correction endpoint -- the AI classification pass
    uses services/classification.py::save_ai_contract_type instead, which
    additionally refuses to overwrite a manual correction and guards
    against a concurrent write via an ETag-conditioned replace. A manual
    correction here always applies unconditionally: user intent always
    wins over whatever the AI previously set.

    Uses an ETag retry loop so that a concurrent set_contract_status write
    (which also replaces the whole document) cannot silently clobber the
    type field -- the two fields live on the same document, so a plain
    upsert from either path would overwrite whatever the other had just
    written.
    """
    container = get_contracts_container()
    _MAX_RETRIES = 5
    for attempt in range(_MAX_RETRIES):
        item = get_contract_by_id(organization_id, contract_id)
        if item is None:
            return False

        contract = ContractDocument.model_validate(item)
        contract.contract_type = contract_type
        contract.contract_type_source = source

        try:
            container.replace_item(
                item=item["id"],
                body=contract.to_item(),
                etag=item["_etag"],
                match_condition=MatchConditions.IfNotModified,
            )
            return True
        except exceptions.CosmosAccessConditionFailedError:
            if attempt == _MAX_RETRIES - 1:
                logger.warning(
                    "set_contract_type gave up after %d retries for contract %s",
                    _MAX_RETRIES,
                    contract_id,
                )
                return False
            # another write landed between our read and replace; re-read and retry
            continue

    return False  # unreachable, but satisfies type checker


def get_version_by_hash(
    organization_id: str,
    file_hash: str,
) -> dict[str, Any] | None:
    rows = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type AND c.fileHash = @hash "
                "ORDER BY c.uploadedAt"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@hash", "value": file_hash},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None


def get_versions_for_contract(
    organization_id: str,
    contract_id: str,
) -> list[dict[str, Any]]:
    """Every version of one contract, newest first."""
    return list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type AND c.contractId = @contract_id "
                "ORDER BY c.versionNumber DESC"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@contract_id", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )


def get_contract_version_by_hash(
    organization_id: str,
    contract_id: str,
    file_hash: str,
) -> dict[str, Any] | None:
    """
    A version of this contract holding the same file, if there is one.

    Scoped to the contract, not the organization: the same file being uploaded
    as a version of this contract twice is a duplicate, while the same file
    living under some other contract is not this contract's concern.
    """
    rows = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type AND c.contractId = @contract_id "
                "AND c.fileHash = @hash ORDER BY c.versionNumber"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@contract_id", "value": contract_id},
                {"name": "@hash", "value": file_hash},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None


def get_version(
    organization_id: str,
    version_id: str,
) -> VersionDocument | None:
    rows = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@id", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )
    return VersionDocument.model_validate(rows[0]) if rows else None


def get_current_version_for_contract(
    organization_id: str,
    contract_id: str,
) -> dict[str, Any] | None:
    """Return the highest versionNumber row for this contract."""
    rows = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND c.contractId = @contract_id "
                "ORDER BY c.versionNumber DESC"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@contract_id", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None


def get_job_for_version(
    organization_id: str,
    version_id: str,
) -> JobDocument | None:
    rows = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.versionId = @version",
            parameters=[
                {"name": "@type", "value": DocumentType.JOB.value},
                {"name": "@version", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )
    return JobDocument.model_validate(rows[0]) if rows else None


def get_jobs_by_version_ids(
    organization_id: str,
    version_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Return jobs mapped by versionId using one Cosmos query."""
    if not version_ids:
        return {}

    jobs = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND ARRAY_CONTAINS(@version_ids, c.versionId)"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.JOB.value},
                {"name": "@version_ids", "value": version_ids},
            ],
            partition_key=organization_id,
        )
    )
    return {job["versionId"]: job for job in jobs}


def get_current_version_job(
    organization_id: str,
    contract_id: str,
) -> dict[str, Any] | None:
    """Return the job for the contract's newest version."""
    versions = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND c.contractId = @contract "
                "ORDER BY c.versionNumber DESC"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@contract", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )
    if not versions:
        return None

    jobs = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.versionId = @version",
            parameters=[
                {"name": "@type", "value": DocumentType.JOB.value},
                {"name": "@version", "value": versions[0]["id"]},
            ],
            partition_key=organization_id,
        )
    )
    return jobs[0] if jobs else None


def get_editor(organization_id: str) -> dict[str, Any] | None:
    rows = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type AND c.role = @role "
                "ORDER BY c.createdAt"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.USER.value},
                {"name": "@role", "value": "editor"},
            ],
            partition_key=organization_id,
        )
    )
    return rows[0] if rows else None


def get_contracts_with_current_versions(
    organization_id: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """
    Return contracts and a mapping from contract ID to current version.

    Contracts and versions share the same container and organization partition.
    """
    rows = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c "
                "WHERE c.type IN (@contract_type, @version_type)"
            ),
            parameters=[
                {
                    "name": "@contract_type",
                    "value": DocumentType.CONTRACT.value,
                },
                {
                    "name": "@version_type",
                    "value": DocumentType.VERSION.value,
                },
            ],
            partition_key=organization_id,
        )
    )

    contracts: list[dict[str, Any]] = []
    versions_by_contract: dict[str, dict[str, Any]] = {}

    for document in rows:
        if document["type"] == DocumentType.CONTRACT.value:
            contracts.append(document)
        elif document["type"] == DocumentType.VERSION.value:
            contract_id = document["contractId"]
            existing = versions_by_contract.get(contract_id)
            if (
                existing is None
                or document["versionNumber"] > existing["versionNumber"]
            ):
                versions_by_contract[contract_id] = document

    return contracts, versions_by_contract


def get_contracts_page(
    organization_id: str,
    offset: int,
    page_size: int,
    name: str | None = None,
    status: str | None = None,
    sort_by: str = "uploaded_date",
    sort_order: str = "desc",
    allowed_ids: set[str] | None = None,
    contract_type: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    sort_field = SORTABLE_FIELDS.get(sort_by, "c.createdAt")
    sort_direction = "ASC" if sort_order == "asc" else "DESC"

    query_parts = ["SELECT * FROM c WHERE c.type = @type"]
    parameters = [
        {"name": "@type", "value": DocumentType.CONTRACT.value}
    ]

    if name:
        query_parts.append("AND CONTAINS(c.name, @name, true)")
        parameters.append({"name": "@name", "value": name})

    if status:
        query_parts.append("AND c.status = @status")
        parameters.append({"name": "@status", "value": status})

    # contract_type lives on the contract document itself (set by the AI
    # classification pass or a manual correction), not on the version, so
    # it is filtered here directly rather than via allowed_ids
    if contract_type:
        query_parts.append("AND c.contractType = @contract_type")
        parameters.append({"name": "@contract_type", "value": contract_type})

    if allowed_ids is not None:
        if not allowed_ids:
            return [], 0

        query_parts.append("AND ARRAY_CONTAINS(@allowed_ids, c.id)")
        parameters.append(
            {"name": "@allowed_ids", "value": list(allowed_ids)}
        )

    count_query = " ".join(
        [
            "SELECT VALUE COUNT(1) FROM c WHERE c.type = @type",
            *query_parts[1:],
        ]
    )
    total_items = list(
        get_contracts_container().query_items(
            query=count_query,
            parameters=parameters,
            partition_key=organization_id,
        )
    )[0]

    page_query_parts = query_parts + [
        f"ORDER BY {sort_field} {sort_direction}",
        "OFFSET @offset LIMIT @limit",
    ]
    page_parameters = parameters + [
        {"name": "@offset", "value": offset},
        {"name": "@limit", "value": page_size},
    ]

    rows = list(
        get_contracts_container().query_items(
            query=" ".join(page_query_parts),
            parameters=page_parameters,
            partition_key=organization_id,
        )
    )
    return rows, total_items


def get_contracts_page_with_versions(
    organization_id: str,
    offset: int,
    page_size: int,
    name: str | None = None,
    status: str | None = None,
    sort_by: str = "uploaded_date",
    sort_order: str = "desc",
    contract_type: str | None = None,
    language: str | None = None,
    uploaded_by: str | None = None,
    uploaded_after: str | None = None,
    uploaded_before: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, int], int]:
    # contract_type is excluded here: it lives on the contract document
    # itself and is filtered directly in get_contracts_page, not via the
    # version-derived allowed_ids set used for language/uploader/date
    allowed_ids = get_contract_ids_matching_version_filters(
        organization_id,
        language,
        uploaded_by,
        uploaded_after,
        uploaded_before,
    )

    contracts, total_items = get_contracts_page(
        organization_id,
        offset,
        page_size,
        name,
        status,
        sort_by,
        sort_order,
        allowed_ids,
        contract_type,
    )

    contract_ids = [contract["id"] for contract in contracts]
    if not contract_ids:
        return contracts, {}, {}, total_items

    versions = list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND ARRAY_CONTAINS(@ids, c.contractId)"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@ids", "value": contract_ids},
            ],
            partition_key=organization_id,
        )
    )

    versions_by_contract: dict[str, dict[str, Any]] = {}
    counts_by_contract: dict[str, int] = {}
    for version in versions:
        contract_id = version["contractId"]
        counts_by_contract[contract_id] = counts_by_contract.get(contract_id, 0) + 1
        existing = versions_by_contract.get(contract_id)
        if (
            existing is None
            or version["versionNumber"] > existing["versionNumber"]
        ):
            versions_by_contract[contract_id] = version

    return contracts, versions_by_contract, counts_by_contract, total_items


def get_contract_ids_matching_version_filters(
    organization_id: str,
    language: str | None = None,
    uploaded_by: str | None = None,
    uploaded_after: str | None = None,
    uploaded_before: str | None = None,
) -> set[str] | None:
    # contract_type is not handled here -- it lives on the contract document
    # (see get_contracts_page), not the version, unlike these fields
    if not any(
        [
            language,
            uploaded_by,
            uploaded_after,
            uploaded_before,
        ]
    ):
        return None

    versions = list(
        get_contracts_container().query_items(
            query=(
                "SELECT c.contractId, c.versionNumber, "
                "c.language, c.uploadedBy, c.uploadedAt "
                "FROM c WHERE c.type = @type"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value}
            ],
            partition_key=organization_id,
        )
    )

    current_version_by_contract: dict[str, dict[str, Any]] = {}
    for version in versions:
        contract_id = version["contractId"]
        existing = current_version_by_contract.get(contract_id)
        if (
            existing is None
            or version["versionNumber"] > existing["versionNumber"]
        ):
            current_version_by_contract[contract_id] = version

    matching_ids: set[str] = set()
    for contract_id, version in current_version_by_contract.items():
        if language and version.get("language") != language:
            continue
        if uploaded_by and version.get("uploadedBy") != uploaded_by:
            continue
        if uploaded_after and version.get("uploadedAt", "") < uploaded_after:
            continue
        if uploaded_before and version.get("uploadedAt", "") > uploaded_before:
            continue

        matching_ids.add(contract_id)

    return matching_ids


def get_user_by_id(
    organization_id: str,
    user_id: str,
) -> dict[str, Any] | None:
    users = list(
        get_contracts_container().query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {"name": "@type", "value": DocumentType.USER.value},
                {"name": "@id", "value": user_id},
            ],
            partition_key=organization_id,
        )
    )
    return users[0] if users else None


def get_paginated_pages(
    organization_id: str,
    version_id: str,
    page: int,
    page_size: int,
) -> tuple[int, list[dict[str, Any]]]:
    pages = list(
        get_chunks_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND c.versionId = @version_id"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.PAGE.value},
                {"name": "@version_id", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )
    pages.sort(key=lambda p: p["pageNumber"])

    total_items = len(pages)
    offset = (page - 1) * page_size
    return total_items, pages[offset : offset + page_size]


def get_distinct_statuses(organization_id: str) -> list[str]:
    return list(
        get_contracts_container().query_items(
            query=(
                "SELECT DISTINCT VALUE c.status "
                "FROM c WHERE c.type = @type"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.CONTRACT.value}
            ],
            partition_key=organization_id,
        )
    )


def get_distinct_contract_types(organization_id: str) -> list[str]:
    """Distinct contract types actually in use, for populating the filter
    dropdown. This is the *used* set, not the full list of possible types --
    see ContractType for every type the classifier/manual correction can
    assign."""
    return list(
        get_contracts_container().query_items(
            query=(
                "SELECT DISTINCT VALUE c.contractType "
                "FROM c WHERE c.type = @type "
                "AND IS_DEFINED(c.contractType) "
                "AND NOT IS_NULL(c.contractType)"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.CONTRACT.value}
            ],
            partition_key=organization_id,
        )
    )


def delete_contract_child_documents(
    organization_id: str,
    contract_id: str,
    version_ids: list[str],
) -> int:
    """Delete contract-related records except versions and the contract itself."""

    container = get_contracts_container()
    deleted = 0

    # Find conversations first because messages reference conversationId.
    conversations = list(
        container.query_items(
            query=(
                "SELECT c.id FROM c "
                "WHERE c.type = @type AND c.contractId = @contractId"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.CONVERSATION.value},
                {"name": "@contractId", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )

    conversation_ids = [row["id"] for row in conversations]

    # Delete messages before their conversations.
    if conversation_ids:
        messages = list(
            container.query_items(
                query=(
                    "SELECT c.id FROM c "
                    "WHERE c.type = @type "
                    "AND ARRAY_CONTAINS(@conversationIds, c.conversationId)"
                ),
                parameters=[
                    {"name": "@type", "value": DocumentType.MESSAGE.value},
                    {"name": "@conversationIds", "value": conversation_ids},
                ],
                partition_key=organization_id,
            )
        )

        for row in messages:
            try:
                container.delete_item(
                    item=row["id"],
                    partition_key=organization_id,
                )
                deleted += 1
            except exceptions.CosmosResourceNotFoundError:
                continue

    # Delete conversations.
    for row in conversations:
        try:
            container.delete_item(
                item=row["id"],
                partition_key=organization_id,
            )
            deleted += 1
        except exceptions.CosmosResourceNotFoundError:
            continue

    # Delete dates and risk findings linked directly to the contract.
    contract_children = list(
        container.query_items(
            query=(
                "SELECT c.id FROM c "
                "WHERE c.contractId = @contractId "
                "AND c.type IN (@dateType, @riskType, @approvalDecisionType)"
            ),
            parameters=[
                {"name": "@contractId", "value": contract_id},
                {"name": "@dateType", "value": DocumentType.CONTRACT_DATE.value},
                {"name": "@riskType", "value": DocumentType.RISK_FINDING.value},
                {
                    "name": "@approvalDecisionType",
                    "value": DocumentType.APPROVAL_DECISION.value,
                },
            ],
            partition_key=organization_id,
        )
    )

    for row in contract_children:
        try:
            container.delete_item(
                item=row["id"],
                partition_key=organization_id,
            )
            deleted += 1
        except exceptions.CosmosResourceNotFoundError:
            continue

    # Jobs reference versionId rather than contractId.
    if version_ids:
        jobs = list(
            container.query_items(
                query=(
                    "SELECT c.id FROM c "
                    "WHERE c.type = @type "
                    "AND ARRAY_CONTAINS(@versionIds, c.versionId)"
                ),
                parameters=[
                    {"name": "@type", "value": DocumentType.JOB.value},
                    {"name": "@versionIds", "value": version_ids},
                ],
                partition_key=organization_id,
            )
        )

        for row in jobs:
            try:
                container.delete_item(
                    item=row["id"],
                    partition_key=organization_id,
                )
                deleted += 1
            except exceptions.CosmosResourceNotFoundError:
                continue

    return deleted


def delete_versions_for_contract(
    organization_id: str,
    contract_id: str,
) -> int:
    """Delete all version documents for one contract."""

    container = get_contracts_container()

    rows = list(
        container.query_items(
            query=(
                "SELECT c.id FROM c "
                "WHERE c.type = @type AND c.contractId = @contractId"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.VERSION.value},
                {"name": "@contractId", "value": contract_id},
            ],
            partition_key=organization_id,
        )
    )

    deleted = 0

    for row in rows:
        try:
            container.delete_item(
                item=row["id"],
                partition_key=organization_id,
            )
            deleted += 1
        except exceptions.CosmosResourceNotFoundError:
            continue

    return deleted

def delete_contract_record(
    organization_id: str,
    contract_id: str,
) -> bool:
    """Delete the contract document itself."""

    container = get_contracts_container()

    try:
        container.delete_item(
            item=contract_id,
            partition_key=organization_id,
        )
        return True
    except exceptions.CosmosResourceNotFoundError:
        return False


def record_contract_deletion_audit(
    organization_id: str,
    contract_id: str,
    deleted_by: str,
) -> ContractDeletionAuditDocument:
    """Write the deletion audit once. Safe to call again during a retry."""

    container = get_contracts_container()
    audit_id = f"contract-deletion-{contract_id}"

    existing = list(
        container.query_items(
            query="SELECT * FROM c WHERE c.type = @type AND c.id = @id",
            parameters=[
                {
                    "name": "@type",
                    "value": DocumentType.CONTRACT_DELETION_AUDIT.value,
                },
                {"name": "@id", "value": audit_id},
            ],
            partition_key=organization_id,
        )
    )

    if existing:
        return ContractDeletionAuditDocument.model_validate(existing[0])

    audit = ContractDeletionAuditDocument(
        id=audit_id,
        organization_id=organization_id,
        contract_id=contract_id,
        deleted_by=deleted_by,
    )

    try:
        container.create_item(audit.to_item())
    except exceptions.CosmosResourceExistsError:
        # Another retry/request already created the audit.
        pass

    return audit