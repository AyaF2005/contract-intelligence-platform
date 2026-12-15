import pytest

from app.documents.enums import ProcessingStatus
from app.services import version_comparison
from app.services.version_comparison import (
    NotEnoughVersionsError,
    SameVersionError,
    VersionNotFoundError,
    VersionNotReadyError,
    comparable_versions,
)

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT = "contract-1"


def version(number, status=ProcessingStatus.DONE.value, run="run"):
    return {
        "id": f"version-{number}",
        "versionNumber": number,
        "processingStatus": status,
        "currentClauseRunId": f"{run}-{number}" if run else None,
    }


def stub_versions(monkeypatch, *versions):
    # the data access returns newest first
    ordered = sorted(versions, key=lambda v: v["versionNumber"], reverse=True)
    monkeypatch.setattr(
        version_comparison, "get_versions_for_contract", lambda org, contract: list(ordered)
    )


def test_without_a_choice_the_latest_two_are_compared(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2), version(3))

    left, right = comparable_versions(ORG, CONTRACT)

    assert left["versionNumber"] == 2
    assert right["versionNumber"] == 3


def test_the_older_version_is_always_on_the_left(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2), version(3))

    left, right = comparable_versions(ORG, CONTRACT, "version-3", "version-1")

    assert left["versionNumber"] == 1
    assert right["versionNumber"] == 3


def test_named_versions_are_used(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2), version(3))

    left, right = comparable_versions(ORG, CONTRACT, "version-1", "version-2")

    assert (left["versionNumber"], right["versionNumber"]) == (1, 2)


def test_naming_one_side_leaves_the_other_at_its_default(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2), version(3))

    left, right = comparable_versions(ORG, CONTRACT, left_id="version-1")

    assert left["versionNumber"] == 1
    assert right["versionNumber"] == 3


def test_a_single_version_has_nothing_to_compare(monkeypatch):
    stub_versions(monkeypatch, version(1))

    with pytest.raises(NotEnoughVersionsError):
        comparable_versions(ORG, CONTRACT)


def test_a_contract_with_no_versions_has_nothing_to_compare(monkeypatch):
    stub_versions(monkeypatch)

    with pytest.raises(NotEnoughVersionsError):
        comparable_versions(ORG, CONTRACT)


def test_the_same_version_on_both_sides_is_refused(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2))

    with pytest.raises(SameVersionError):
        comparable_versions(ORG, CONTRACT, "version-2", "version-2")


def test_a_version_of_another_contract_is_refused(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2))

    with pytest.raises(VersionNotFoundError) as raised:
        comparable_versions(ORG, CONTRACT, "version-9", "version-2")

    assert raised.value.version_id == "version-9"


def test_a_version_still_processing_cannot_be_compared(monkeypatch):
    stub_versions(
        monkeypatch, version(1), version(2, status=ProcessingStatus.EXTRACTING.value)
    )

    with pytest.raises(VersionNotReadyError) as raised:
        comparable_versions(ORG, CONTRACT)

    assert raised.value.version_number == 2
    assert "processing" in raised.value.reason


def test_a_version_without_clauses_cannot_be_compared(monkeypatch):
    stub_versions(monkeypatch, version(1, run=None), version(2))

    with pytest.raises(VersionNotReadyError) as raised:
        comparable_versions(ORG, CONTRACT)

    assert raised.value.version_number == 1
    assert "clauses" in raised.value.reason


def test_a_failed_version_cannot_be_compared(monkeypatch):
    stub_versions(monkeypatch, version(1), version(2, status=ProcessingStatus.FAILED.value))

    with pytest.raises(VersionNotReadyError):
        comparable_versions(ORG, CONTRACT)


def test_gaps_in_version_numbers_do_not_matter(monkeypatch):
    stub_versions(monkeypatch, version(1), version(4), version(9))

    left, right = comparable_versions(ORG, CONTRACT)

    assert (left["versionNumber"], right["versionNumber"]) == (4, 9)
