"""
Remove fake contract data while preserving contracts loaded from PDF fixtures.

A contract is considered real when any of its versions has a SHA-256 file hash
matching one of the PDF fixtures in tests/fixtures/contracts.

The script keeps the complete group of every real contract, including all its
versions and jobs. Organization and user documents are never queried or
deleted.

Usage:

    python scripts/clear_fake_contracts.py

The command above performs a dry run only.

To execute deletion:

    python scripts/clear_fake_contracts.py --confirm

Deletion also requires typing the exact confirmation phrase shown by the
script.
"""

import argparse
import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from azure.core.exceptions import ServiceRequestError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(PROJECT_ROOT))

from app.core.config import settings  # noqa: E402
from app.core.cosmos import get_contracts_container  # noqa: E402
from app.data_access.chunks import delete_chunks_for_version  # noqa: E402
from app.documents.enums import DocumentType  # noqa: E402

FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures" / "contracts"
HASH_CHUNK_SIZE = 1024 * 1024
CONFIRMATION_TEXT = "DELETE FAKE CONTRACTS"


@dataclass
class CleanupPlan:
    """Documents that belong to fake contract groups."""

    contracts: list[dict[str, Any]]
    versions: list[dict[str, Any]]
    jobs: list[dict[str, Any]]


def get_fixture_hashes(
    fixtures_dir: Path = FIXTURES_DIR,
) -> set[str]:
    """Return SHA-256 hashes for every PDF fixture."""

    pdf_paths = sorted(fixtures_dir.glob("*.pdf"))

    if not pdf_paths:
        raise RuntimeError(
            f"No PDF fixtures found in {fixtures_dir}."
        )

    hashes = set()

    for path in pdf_paths:
        digest = hashlib.sha256()

        with path.open("rb") as source:
            while chunk := source.read(HASH_CHUNK_SIZE):
                digest.update(chunk)

        hashes.add(digest.hexdigest())

    return hashes


def build_cleanup_plan(
    documents: list[dict[str, Any]],
    fixture_hashes: set[str],
) -> CleanupPlan:
    """
    Build a cleanup plan for complete fake contract groups.

    If any version of a contract matches a fixture hash, the complete contract
    group is preserved. Orphan versions and jobs are not deleted.
    """

    contracts = [
        document
        for document in documents
        if document.get("type") == DocumentType.CONTRACT.value
    ]
    versions = [
        document
        for document in documents
        if document.get("type") == DocumentType.VERSION.value
    ]
    jobs = [
        document
        for document in documents
        if document.get("type") == DocumentType.JOB.value
    ]

    contract_ids = {
        contract["id"]
        for contract in contracts
    }

    real_contract_ids = {
        version["contractId"]
        for version in versions
        if version.get("contractId") in contract_ids
        and version.get("fileHash") in fixture_hashes
    }

    fake_contract_ids = contract_ids - real_contract_ids

    fake_contracts = sorted(
        (
            contract
            for contract in contracts
            if contract["id"] in fake_contract_ids
        ),
        key=lambda contract: contract["id"],
    )

    fake_versions = sorted(
        (
            version
            for version in versions
            if version.get("contractId") in fake_contract_ids
        ),
        key=lambda version: version["id"],
    )

    fake_version_ids = {
        version["id"]
        for version in fake_versions
    }

    fake_jobs = sorted(
        (
            job
            for job in jobs
            if job.get("versionId") in fake_version_ids
        ),
        key=lambda job: job["id"],
    )

    return CleanupPlan(
        contracts=fake_contracts,
        versions=fake_versions,
        jobs=fake_jobs,
    )


def get_cleanup_documents(
    organization_id: str,
) -> list[dict[str, Any]]:
    """Read contract, version, and job documents for one organization."""

    return list(
        get_contracts_container().query_items(
            query=(
                "SELECT * FROM c WHERE "
                "c.type = @contract_type OR "
                "c.type = @version_type OR "
                "c.type = @job_type"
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
                {
                    "name": "@job_type",
                    "value": DocumentType.JOB.value,
                },
            ],
            partition_key=organization_id,
        )
    )


def print_cleanup_plan(
    plan: CleanupPlan,
    confirm: bool,
) -> None:
    """Print the cleanup mode and every selected contract group."""

    mode = "DELETE" if confirm else "DRY RUN"

    print(f"Mode: {mode}")
    print(f"Contracts selected: {len(plan.contracts)}")
    print(f"Versions selected: {len(plan.versions)}")
    print(f"Jobs selected: {len(plan.jobs)}")

    if not plan.contracts:
        print("No fake contracts found.")
        return

    print("\nFake contracts:")

    for contract in plan.contracts:
        name = contract.get("name") or "Unnamed contract"
        print(f"- {name} ({contract['id']})")

    if plan.versions:
        print("\nVersions:")

        for version in plan.versions:
            print(
                f"- {version['id']} "
                f"(contract: {version.get('contractId', 'unknown')})"
            )

    if plan.jobs:
        print("\nJobs:")

        for job in plan.jobs:
            print(
                f"- {job['id']} "
                f"(version: {job.get('versionId', 'unknown')})"
            )


def execute_cleanup_plan(
    organization_id: str,
    plan: CleanupPlan,
) -> None:
    """
    Execute deletion in child-first order.

    Chunks are deleted before jobs, versions, and contracts.
    """

    container = get_contracts_container()

    for version in plan.versions:
        delete_chunks_for_version(
            organization_id,
            version["id"],
        )

    for job in plan.jobs:
        container.delete_item(
            item=job["id"],
            partition_key=organization_id,
        )

    for version in plan.versions:
        container.delete_item(
            item=version["id"],
            partition_key=organization_id,
        )

    for contract in plan.contracts:
        container.delete_item(
            item=contract["id"],
            partition_key=organization_id,
        )


def clear_fake_contracts(
    organization_id: str,
    fixtures_dir: Path = FIXTURES_DIR,
    *,
    confirm: bool = False,
) -> CleanupPlan:
    """Build, display, and optionally execute the cleanup plan."""

    fixture_hashes = get_fixture_hashes(fixtures_dir)
    documents = get_cleanup_documents(organization_id)

    plan = build_cleanup_plan(
        documents,
        fixture_hashes,
    )

    print_cleanup_plan(
        plan,
        confirm,
    )

    if confirm and plan.contracts:
        execute_cleanup_plan(
            organization_id,
            plan,
        )
        print("\nCleanup complete.")
    elif not confirm and plan.contracts:
        print(
            "\nDry run only. No documents were deleted. "
            "Use --confirm to request deletion."
        )

    return plan


def request_confirmation() -> bool:
    """Require an exact phrase before allowing destructive cleanup."""

    print("\nWARNING: This operation permanently deletes Cosmos documents.")
    print("Review the dry-run output before executing this command.")

    response = input(
        f'Type "{CONFIRMATION_TEXT}" to continue: '
    )

    return response == CONFIRMATION_TEXT


def parse_args(
    argv: list[str] | None = None,
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Remove fake contracts while preserving the real PDF fixtures."
        )
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help=(
            "Request deletion. An exact confirmation phrase is also required."
        ),
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()

    if args.confirm and not request_confirmation():
        print("Cleanup cancelled. No documents were deleted.")
        return

    organization_id = str(
        settings.DEVELOPMENT_ORGANIZATION_ID
    )

    try:
        clear_fake_contracts(
            organization_id,
            confirm=args.confirm,
        )
    except ServiceRequestError as exc:
        raise SystemExit(
            "Could not connect to Cosmos DB. Check COSMOS_ENDPOINT and run "
            "the script in an environment with Cosmos access."
        ) from exc
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()