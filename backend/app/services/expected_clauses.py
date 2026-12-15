"""
The clauses a contract is expected to contain, keyed by its semantic type (US 203).

Each profile is a small, fixed set of ``ClauseCategory`` values that a contract
of that type is normally expected to contain. Story 203 compares this set
against the categories actually found by clause extraction/categorisation and
reports the difference as missing-clause findings.

These profiles are a review aid, not a statement of legal requirement. They were
derived from the contract fixtures in ``tests/fixtures/contracts``; how much
evidence stands behind each one is recorded in ``PROFILE_EVIDENCE``:

- ``validated``   -- NDA (two fixtures) and Employment (the fixture the
  categorisation alias table itself was built from).
- ``provisional`` -- Service, Framework and Lease: one imperfect sample each,
  so the profile is kept deliberately small -- only categories that are
  strongly characteristic of the type AND that the current pipeline detects
  reliably.

Types with no profile -- ``OTHER``, and ``VENDOR`` / ``PARTNERSHIP`` /
``LICENSING`` (no fixture evidence yet) -- yield no missing-clause findings
rather than being measured against a guess.
"""

from app.documents.enums import ClauseCategory, ContractType

EXPECTED_BY_TYPE: dict[ContractType, frozenset[ClauseCategory]] = {
    ContractType.NDA: frozenset(
        {
            ClauseCategory.CONFIDENTIALITY,
            ClauseCategory.GOVERNING_LAW,
        }
    ),
    ContractType.EMPLOYMENT: frozenset(
        {
            ClauseCategory.EMPLOYMENT_TERMS,
            ClauseCategory.COMPENSATION,
            ClauseCategory.LEAVE,
        }
    ),
    ContractType.SERVICE_AGREEMENT: frozenset(
        {
            ClauseCategory.PAYMENT_TERMS,
            ClauseCategory.CONFIDENTIALITY,
            ClauseCategory.GOVERNING_LAW,
            ClauseCategory.TERMINATION,
        }
    ),
    ContractType.FRAMEWORK_AGREEMENT: frozenset(
        {
            ClauseCategory.PAYMENT_TERMS,
            ClauseCategory.LIABILITY,
            ClauseCategory.GOVERNING_LAW,
            ClauseCategory.TERMINATION,
        }
    ),
    ContractType.LEASE: frozenset(
        {
            ClauseCategory.PAYMENT_TERMS,
            ClauseCategory.TERMINATION,
        }
    ),
}


# Documentation only: how much fixture evidence stands behind each profile.
# Never a runtime input, never a numeric score.
PROFILE_EVIDENCE: dict[ContractType, str] = {
    ContractType.NDA: "validated",
    ContractType.EMPLOYMENT: "validated",
    ContractType.SERVICE_AGREEMENT: "provisional",
    ContractType.FRAMEWORK_AGREEMENT: "provisional",
    ContractType.LEASE: "provisional",
}


def expected_for(contract_type: ContractType) -> frozenset[ClauseCategory]:
    """The clause categories a contract of this type is expected to contain.

    Returns an empty set for ``ContractType.OTHER`` and for any type without a
    profile, so an unknown or unsupported contract produces no missing-clause
    findings.
    """
    return EXPECTED_BY_TYPE.get(contract_type, frozenset())
