"""
Recognising an upload as a new version of a contract already held.

Someone revising a contract drops the new draft on the upload page without
saying what it belongs to, and it lands as a separate contract that shares
nothing with the original. Comparing the two is then impossible, because the
comparison works version to version within one contract.

Two signals run here, both before the processing pipeline so a match costs
nothing: the file's hash, which is already computed on every upload, and the
filename with its revision marks stripped. Neither ever attaches anything --
they only put the question to the reader, who decides.
"""

import re
from typing import Any

from app.data_access.contracts import get_contracts_with_current_versions

# revision marks people put in filenames, stripped before names are compared
_REVISION_MARKS = re.compile(
    r"""
    (?:
        [ _-]* \( \d+ \)            # (1), (2)
      | [ _-]* v \.? \s? \d+ (?:\.\d+)*   # v2, v 2, v1.3
      | [ _-]* (?:version|rev|draft) \.? \s? \d*
      | [ _-]* (?:final|latest|clean|signed|executed|copy|updated|amended)
      | [ _-]* \d{4} [-_.] \d{2} [-_.] \d{2}   # 2026-09-06
      | [ _-]* \d{2} [-_.] \d{2} [-_.] \d{4}
    )+ \s* $
    """,
    re.IGNORECASE | re.VERBOSE,
)

_SEPARATORS = re.compile(r"[\s_\-.]+")


class VersionCandidate:
    """A contract the upload might be a new version of, and why we think so."""

    def __init__(self, contract_id: str, name: str, next_version: int, reason: str, certain: bool):
        self.contract_id = contract_id
        self.name = name
        self.next_version = next_version
        self.reason = reason
        # certain enough to preselect the offer rather than merely raise it
        self.certain = certain


def without_revision_marks(stem: str) -> str:
    """The stem with any trailing v2, (1), _final and the like taken off."""
    previous = None
    # "MSA_v2_final" carries two marks, so strip until nothing is left to strip
    while previous != stem:
        previous = stem
        stem = _REVISION_MARKS.sub("", stem).strip()

    return stem


def normalised_stem(filename: str | None) -> str:
    """A filename reduced to the part that names the contract rather than the draft."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name

    return _SEPARATORS.sub(" ", without_revision_marks(stem)).strip().lower()


def find_version_candidate(
    organization_id: str, filename: str | None, file_hash: str
) -> VersionCandidate | None:
    """
    The contract this upload looks like a new version of, or None.

    None is the ordinary answer: most uploads are new contracts, and saying so
    by staying quiet is better than asking about every one of them.
    """
    stem = normalised_stem(filename)
    if not stem:
        return None

    contracts, current = get_contracts_with_current_versions(organization_id)

    for contract in contracts:
        version = current.get(contract["id"])
        if version is None:
            continue

        # the same bytes under another contract is a re-upload of that one
        if version.get("fileHash") == file_hash:
            return _candidate(contract, version, "the same file is already held as", certain=True)

    for contract in contracts:
        version = current.get(contract["id"])
        if version is None:
            continue

        if normalised_stem(version.get("fileName")) == stem:
            return _candidate(contract, version, "its file is named the same as", certain=True)

        if normalised_stem(contract["name"]) == stem:
            return _candidate(contract, version, "it is named the same as", certain=False)

    return None


def _candidate(
    contract: dict[str, Any], version: dict[str, Any], reason: str, certain: bool
) -> VersionCandidate:
    return VersionCandidate(
        contract_id=contract["id"],
        name=contract["name"],
        next_version=int(version.get("versionNumber", 0)) + 1,
        reason=reason,
        certain=certain,
    )
