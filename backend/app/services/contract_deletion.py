from app.data_access.chunks import delete_documents_for_versions
from app.data_access.contracts import (
    delete_contract_child_documents,
    delete_contract_record,
    delete_versions_for_contract,
    get_contract_by_id,
    get_versions_for_contract,
    record_contract_deletion_audit,
)
from app.storage import get_storage


class ContractNotFoundError(Exception):
    """The requested contract does not exist."""


def hard_delete_contract(
    organization_id: str,
    contract_id: str,
    deleted_by: str,
) -> None:
    """Permanently delete a contract and all of its related data."""

    # 1. Make sure the contract exists.
    contract = get_contract_by_id(organization_id, contract_id)
    if contract is None:
        raise ContractNotFoundError(contract_id)

    # 2. Read versions BEFORE deleting anything.
    # We need their IDs for Cosmos cleanup and file paths for blob deletion.
    versions = get_versions_for_contract(
        organization_id,
        contract_id,
    )

    version_ids = [version["id"] for version in versions]

    file_paths = [
        version["filePath"]
        for version in versions
        if version.get("filePath")
    ]

    # 3. Audit FIRST.
    record_contract_deletion_audit(
        organization_id,
        contract_id,
        deleted_by,
    )

    # 4. Delete derived data from the chunks container.
    delete_documents_for_versions(
        organization_id,
        version_ids,
    )

    # 5. Delete child data from the contracts container.
    delete_contract_child_documents(
        organization_id,
        contract_id,
        version_ids,
    )

    # 6. Delete uploaded files.
    # delete() is idempotent, so already-missing files are okay.
    storage = get_storage()

    for file_path in file_paths:
        storage.delete(file_path)

    # 7. Versions are no longer needed once their files are gone.
    delete_versions_for_contract(
        organization_id,
        contract_id,
    )

    # 8. Parent LAST.
    delete_contract_record(
        organization_id,
        contract_id,
    )