"""
Re-runs extraction, chunking and embedding for a contract's current version.

Deletes its existing chunks first, so a shorter re-chunk never leaves stale
chunks behind. Useful when a job failed or the chunking logic changed.

Usage:
    python scripts/reprocess.py <contract_id>
    python scripts/reprocess.py --fix-status

--fix-status only corrects the status on contracts that were stored before the
pipeline started setting it. It reads what is already there and does not extract
anything again.
"""
import logging
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.core.config import settings  # noqa: E402
from app.data_access.chunks import delete_chunks_for_version  # noqa: E402
from app.data_access.contracts import (  # noqa: E402
    get_contracts,
    get_current_version_for_contract,
    set_contract_status,
)
from app.documents.enums import ProcessingStatus  # noqa: E402
from app.services.processing import contract_status_for, process_version  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("azure").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


def reprocess(organization_id: str, contract_id: str) -> None:
    version = get_current_version_for_contract(organization_id, contract_id)
    if version is None:
        logger.error("Contract %s has no version to reprocess", contract_id)
        return

    version_id = version["id"]
    deleted = delete_chunks_for_version(organization_id, version_id)
    logger.info("Deleted %d existing chunk(s) for version %s", deleted, version_id)

    logger.info("Reprocessing version %s", version_id)
    process_version(organization_id, version_id)
    logger.info("Done.")


def fix_contract_statuses(organization_id: str) -> int:
    """Brings every contract in line with its current version. Returns how many changed."""
    changed = 0
    skipped = 0

    for contract in get_contracts(organization_id):
        version = get_current_version_for_contract(organization_id, contract["id"])
        if version is None:
            continue

        # these documents are the old ones, so do not assume every field is there
        name = contract.get("name", contract["id"])
        current = contract.get("status")
        try:
            processing_status = ProcessingStatus(version.get("processingStatus"))
        except ValueError:
            logger.warning(
                "%s: skipped, version has an unknown status %r",
                name[:50],
                version.get("processingStatus"),
            )
            continue

        wanted = contract_status_for(processing_status)
        if current == wanted.value:
            continue

        try:
            set_contract_status(organization_id, contract["id"], wanted)
        except Exception as exc:
            # one unreadable document must not stop the rest from being repaired
            logger.warning("%s: skipped, %s", name[:50], exc.__class__.__name__)
            skipped += 1
            continue

        logger.info("%s: %s -> %s", name[:50], current, wanted.value)
        changed += 1

    logger.info("Updated %d contract(s).", changed)
    if skipped:
        logger.warning("Skipped %d contract(s) that could not be read.", skipped)
    return changed


def main() -> None:
    if len(sys.argv) != 2:
        logger.error("Usage: python scripts/reprocess.py <contract_id> | --fix-status")
        sys.exit(1)

    organization_id = str(settings.DEVELOPMENT_ORGANIZATION_ID)
    if sys.argv[1] == "--fix-status":
        fix_contract_statuses(organization_id)
    else:
        reprocess(organization_id, sys.argv[1])


if __name__ == "__main__":
    main()
