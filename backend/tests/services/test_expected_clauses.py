import pytest

from app.documents.enums import ClauseCategory, ContractType
from app.services.expected_clauses import (
    EXPECTED_BY_TYPE,
    PROFILE_EVIDENCE,
    expected_for,
)

# the five semantic types V1 profiles; OTHER is deliberately excluded
PROFILED_TYPES = [
    ContractType.NDA,
    ContractType.EMPLOYMENT,
    ContractType.SERVICE_AGREEMENT,
    ContractType.FRAMEWORK_AGREEMENT,
    ContractType.LEASE,
]


@pytest.mark.parametrize(
    "contract_type, expected",
    [
        (
            ContractType.NDA,
            {ClauseCategory.CONFIDENTIALITY, ClauseCategory.GOVERNING_LAW},
        ),
        (
            ContractType.EMPLOYMENT,
            {
                ClauseCategory.EMPLOYMENT_TERMS,
                ClauseCategory.COMPENSATION,
                ClauseCategory.LEAVE,
            },
        ),
        (
            ContractType.SERVICE_AGREEMENT,
            {
                ClauseCategory.PAYMENT_TERMS,
                ClauseCategory.CONFIDENTIALITY,
                ClauseCategory.GOVERNING_LAW,
                ClauseCategory.TERMINATION,
            },
        ),
        (
            ContractType.FRAMEWORK_AGREEMENT,
            {
                ClauseCategory.PAYMENT_TERMS,
                ClauseCategory.LIABILITY,
                ClauseCategory.GOVERNING_LAW,
                ClauseCategory.TERMINATION,
            },
        ),
        (
            ContractType.LEASE,
            {ClauseCategory.PAYMENT_TERMS, ClauseCategory.TERMINATION},
        ),
    ],
)
def test_expected_for_returns_the_agreed_profile(contract_type, expected):
    assert expected_for(contract_type) == expected


def test_expected_for_other_is_empty():
    assert expected_for(ContractType.OTHER) == frozenset()


def test_other_has_no_profile_entry():
    assert ContractType.OTHER not in EXPECTED_BY_TYPE


def test_expected_for_returns_an_immutable_set():
    assert isinstance(expected_for(ContractType.NDA), frozenset)


@pytest.mark.parametrize("contract_type", PROFILED_TYPES)
def test_every_named_type_has_a_profile(contract_type):
    assert contract_type in EXPECTED_BY_TYPE


@pytest.mark.parametrize("contract_type", PROFILED_TYPES)
def test_profiles_are_small_and_non_empty(contract_type):
    # a profile is a short, characteristic set -- not "everything in one sample"
    assert 2 <= len(EXPECTED_BY_TYPE[contract_type]) <= 4


@pytest.mark.parametrize("contract_type", PROFILED_TYPES)
def test_profile_categories_are_real_and_never_other(contract_type):
    for category in EXPECTED_BY_TYPE[contract_type]:
        assert isinstance(category, ClauseCategory)
        assert category is not ClauseCategory.OTHER


@pytest.mark.parametrize("contract_type", PROFILED_TYPES)
def test_every_profiled_type_has_an_evidence_label(contract_type):
    assert PROFILE_EVIDENCE[contract_type] in {"validated", "provisional"}


def test_nda_and_employment_are_the_validated_profiles():
    validated = {t for t, label in PROFILE_EVIDENCE.items() if label == "validated"}
    assert validated == {ContractType.NDA, ContractType.EMPLOYMENT}


def test_services_framework_and_lease_are_provisional():
    provisional = {t for t, label in PROFILE_EVIDENCE.items() if label == "provisional"}
    assert provisional == {
        ContractType.SERVICE_AGREEMENT,
        ContractType.FRAMEWORK_AGREEMENT,
        ContractType.LEASE,
    }


def test_evidence_labels_cover_exactly_the_profiled_types():
    assert set(PROFILE_EVIDENCE) == set(EXPECTED_BY_TYPE)
