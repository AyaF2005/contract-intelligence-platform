"""
Extracts clauses for contracts stored before extraction ran during processing.

Only touches versions that finished processing and have no clause run yet, so
it is safe to run more than once and never re-extracts a contract that already
has clauses.

Usage:
    python scripts/backfill_clauses.py            # lists what it would do
    python scripts/backfill_clauses.py --run      # extracts
"""

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(PROJECT_ROOT))

from app.core.config import settings  # noqa: E402
from app.data_access.contracts import (  # noqa: E402
    get_contracts_with_current_versions,
)
from app.documents.enums import ProcessingStatus  # noqa: E402
from app.services.clause_extraction import extract_and_save_clauses  # noqa: E402

logging.basicConfig(level=logging.WARNING)


def needs_clauses(version: dict) -> bool:
    """A processed version that no clause run has committed for yet."""
    return (
        version.get("processingStatus") == ProcessingStatus.DONE.value
        and not version.get("currentClauseRunId")
    )


def backfill(organization_id: str, run: bool) -> None:
    contracts, current = get_contracts_with_current_versions(organization_id)

    pending = [
        (contract, current[contract["id"]])
        for contract in contracts
        if contract["id"] in current and needs_clauses(current[contract["id"]])
    ]

    if not pending:
        print("Nothing to backfill.")
        return

    print(f"{len(pending)} contract(s) without clauses:")
    for contract, _ in pending:
        print(f"  {contract['name']}")

    if not run:
        print("\nDry run. Pass --run to extract.")
        return

    print()
    for contract, version in pending:
        try:
            clauses = extract_and_save_clauses(organization_id, version, contract)
            print(f"  {len(clauses):3d} clauses  {contract['name']}")
        except Exception as error:
            print(f"  failed      {contract['name']} - {type(error).__name__}: {error}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="extract, rather than list")
    parser.add_argument(
        "--organization",
        default=str(settings.DEVELOPMENT_ORGANIZATION_ID),
        help="organization to backfill",
    )
    args = parser.parse_args()

    backfill(args.organization, args.run)


if __name__ == "__main__":
    main()
