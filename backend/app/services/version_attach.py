"""
Filing a contract that turned out to be a draft of another one.

When a revision is uploaded without saying what it belongs to, it lands as a
contract of its own and is read as one. Once that is noticed -- by the reader
or by the similarity check -- the file has to move: it becomes the next version
of the contract it really belongs to, and the standalone goes away.

The new version is written before the old contract is removed. A failure part
way through therefore leaves a duplicate, which is recoverable, rather than a
hole where the document used to be.
"""

import logging
from typing import Any

from fastapi import UploadFile

from app.data_access.contracts import (
    get_contract_by_id,
    get_current_version_for_contract,
)
from app.documents.shapes import JobDocument, VersionDocument
from app.services.contract_deletion import hard_delete_contract
from app.services.upload import store_version
from app.storage import get_storage

logger = logging.getLogger(__name__)


class ContractMissingError(Exception):
    """One of the two contracts is not there."""

    def __init__(self, contract_id: str):
        self.contract_id = contract_id
        super().__init__(contract_id)


class SameContractError(Exception):
    """A contract cannot be filed as a version of itself."""


class NothingToMoveError(Exception):
    """The contract being moved has no stored file behind it."""


def attach_as_version(
    organization_id: str,
    source_contract_id: str,
    target_contract_id: str,
    user: dict[str, Any],
) -> tuple[VersionDocument, JobDocument]:
    """
    Move a whole contract into another as its next version.

    Returns the version created on the target and the job that will read it.
    The source contract and everything extracted from it are deleted once the
    move has landed.
    """
    if source_contract_id == target_contract_id:
        raise SameContractError

    source = get_contract_by_id(organization_id, source_contract_id)
    if source is None:
        raise ContractMissingError(source_contract_id)

    target = get_contract_by_id(organization_id, target_contract_id)
    if target is None:
        raise ContractMissingError(target_contract_id)

    version = get_current_version_for_contract(organization_id, source_contract_id)
    if version is None or not version.get("filePath"):
        raise NothingToMoveError

    storage = get_storage()
    with storage.open(version["filePath"]) as stored:
        upload = UploadFile(file=stored, filename=version["fileName"])
        moved, job = store_version(
            user,
            target,
            upload,
            version["fileHash"],
            int(version.get("fileSizeBytes") or 0),
        )

    # only once the file is safely under its new contract
    hard_delete_contract(organization_id, source_contract_id, user["id"])

    logger.info(
        "moved contract %s into %s as version %s",
        source_contract_id,
        target_contract_id,
        moved.version_number,
    )
    return moved, job
