import pytest

from app.services import version_detection
from app.services.upload import contract_name
from app.services.version_detection import find_version_candidate, normalised_stem

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("Acme MSA.pdf", "acme msa"),
        ("Acme_MSA_v2.pdf", "acme msa"),
        ("Acme-MSA-final.pdf", "acme msa"),
        ("Acme MSA (1).pdf", "acme msa"),
        ("Acme_MSA_v2_final.pdf", "acme msa"),
        ("Acme MSA version 3.pdf", "acme msa"),
        ("Acme MSA 2026-09-06.pdf", "acme msa"),
        ("Acme MSA signed.pdf", "acme msa"),
        ("C:\\\\Users\\\\me\\\\Acme MSA v4.pdf", "acme msa"),
        ("NDA.pdf", "nda"),
    ],
)
def test_revision_marks_are_stripped_from_a_filename(filename, expected):
    assert normalised_stem(filename) == expected


@pytest.mark.parametrize("filename", ["v2.pdf", "final.pdf", "", None, "   .pdf"])
def test_a_filename_that_is_only_a_revision_mark_says_nothing(filename):
    assert normalised_stem(filename) == ""


def contract(contract_id, name):
    return {"id": contract_id, "name": name}


def version(number=1, file_name="Acme MSA.pdf", file_hash="hash-a"):
    return {"versionNumber": number, "fileName": file_name, "fileHash": file_hash}


def stub_held(monkeypatch, contracts, versions):
    monkeypatch.setattr(
        version_detection,
        "get_contracts_with_current_versions",
        lambda org: (contracts, versions),
    )


def test_a_matching_filename_is_offered_as_the_next_version(monkeypatch):
    stub_held(monkeypatch, [contract("c1", "Acme MSA")], {"c1": version(number=2)})

    found = find_version_candidate(ORG, "Acme_MSA_v3.pdf", "hash-new")

    assert found is not None
    assert found.contract_id == "c1"
    assert found.next_version == 3
    assert found.certain is True


def test_the_same_file_under_another_contract_is_recognised(monkeypatch):
    stub_held(
        monkeypatch,
        [contract("c1", "Some other name")],
        {"c1": version(file_name="Totally different.pdf", file_hash="hash-a")},
    )

    found = find_version_candidate(ORG, "Whatever.pdf", "hash-a")

    assert found is not None
    assert found.contract_id == "c1"
    assert "same file" in found.reason


def test_the_hash_wins_over_a_name_match(monkeypatch):
    stub_held(
        monkeypatch,
        [contract("c1", "Acme MSA"), contract("c2", "Northwind NDA")],
        {
            "c1": version(file_name="Acme MSA.pdf", file_hash="hash-a"),
            "c2": version(file_name="Northwind NDA.pdf", file_hash="hash-b"),
        },
    )

    found = find_version_candidate(ORG, "Acme MSA v2.pdf", "hash-b")

    assert found is not None
    assert found.contract_id == "c2"


def test_the_contract_name_matching_is_offered_less_certainly(monkeypatch):
    stub_held(
        monkeypatch,
        [contract("c1", "Acme MSA")],
        {"c1": version(file_name="something-else-entirely.pdf")},
    )

    found = find_version_candidate(ORG, "Acme MSA.pdf", "hash-new")

    assert found is not None
    assert found.certain is False


def test_an_unrelated_upload_is_left_alone(monkeypatch):
    stub_held(monkeypatch, [contract("c1", "Acme MSA")], {"c1": version()})

    assert find_version_candidate(ORG, "Northwind NDA.pdf", "hash-new") is None


def test_nothing_held_means_nothing_to_match(monkeypatch):
    stub_held(monkeypatch, [], {})

    assert find_version_candidate(ORG, "Acme MSA.pdf", "hash-new") is None


def test_a_nameless_upload_is_left_alone(monkeypatch):
    stub_held(monkeypatch, [contract("c1", "Acme MSA")], {"c1": version()})

    assert find_version_candidate(ORG, "v2.pdf", "hash-new") is None


def test_a_contract_with_no_current_version_is_skipped(monkeypatch):
    stub_held(monkeypatch, [contract("c1", "Acme MSA")], {})

    assert find_version_candidate(ORG, "Acme MSA.pdf", "hash-new") is None


def test_the_next_version_follows_the_current_one(monkeypatch):
    stub_held(monkeypatch, [contract("c1", "Acme MSA")], {"c1": version(number=7)})

    found = find_version_candidate(ORG, "Acme MSA v8.pdf", "hash-new")

    assert found is not None
    assert found.next_version == 8


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("Test_Mutual_NDA_V1.pdf", "Test_Mutual_NDA"),
        ("Acme MSA v2.pdf", "Acme MSA"),
        ("lease.pdf", "lease"),
        ("no-extension", "no-extension"),
        # nothing but a revision mark, so the original is kept rather than lost
        ("v2.pdf", "v2"),
        (None, "Untitled contract"),
        ("   .pdf", "Untitled contract"),
    ],
)
def test_a_contract_is_named_without_the_draft_it_came_from(filename, expected):
    assert contract_name(filename) == expected
