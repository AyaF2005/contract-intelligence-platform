"""
Comparing a contract against its own earlier self.

The clause engine already works version to version -- ``compare_versions`` takes
two version documents and pairs their clauses. What was missing was choosing
them: the only route handed it the current version of two different contracts,
which answers a question nobody asks. This picks two versions of one contract,
defaulting to the two most recent.

Left is always the older side and right the newer, so a change reads forward:
what the last draft said, then what this one says.
"""

from typing import Any

from app.data_access.contracts import get_versions_for_contract
from app.documents.enums import ProcessingStatus


class NotEnoughVersionsError(Exception):
    """A contract with one version has nothing to compare against."""


class VersionNotFoundError(Exception):
    """The version asked for is not a version of this contract."""

    def __init__(self, version_id: str):
        self.version_id = version_id
        super().__init__(version_id)


class SameVersionError(Exception):
    """Both sides named the same version."""


class VersionNotReadyError(Exception):
    """A version that has not been processed cannot be compared."""

    def __init__(self, version_number: int, reason: str):
        self.version_number = version_number
        self.reason = reason
        super().__init__(reason)


def comparable_versions(
    organization_id: str,
    contract_id: str,
    left_id: str | None = None,
    right_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    The two versions to compare, older first.

    With neither side named this is the previous version against the latest,
    which is what someone opening the page almost always wants.
    """
    versions = get_versions_for_contract(organization_id, contract_id)
    if len(versions) < 2:
        raise NotEnoughVersionsError

    if left_id is None and right_id is None:
        # newest first, so the latest and the one before it
        return _checked(versions[1]), _checked(versions[0])

    by_id = {version["id"]: version for version in versions}
    left = _pick(by_id, left_id, versions[1])
    right = _pick(by_id, right_id, versions[0])

    if left["id"] == right["id"]:
        raise SameVersionError

    # named in either order, but always compared oldest to newest
    if left["versionNumber"] > right["versionNumber"]:
        left, right = right, left

    return _checked(left), _checked(right)


def _pick(
    by_id: dict[str, dict[str, Any]], version_id: str | None, fallback: dict[str, Any]
) -> dict[str, Any]:
    if version_id is None:
        return fallback
    version = by_id.get(version_id)
    if version is None:
        raise VersionNotFoundError(version_id)
    return version


def _checked(version: dict[str, Any]) -> dict[str, Any]:
    """The version, if it holds a finished extraction to compare."""
    number = version.get("versionNumber", 0)

    if version.get("processingStatus") != ProcessingStatus.DONE.value:
        raise VersionNotReadyError(number, "has not finished processing")
    if not version.get("currentClauseRunId"):
        raise VersionNotReadyError(number, "has no clauses extracted")

    return version
