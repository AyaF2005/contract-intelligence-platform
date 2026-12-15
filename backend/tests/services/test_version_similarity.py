from app.documents.enums import ProcessingStatus, SummaryFieldKey
from app.documents.shapes import ClauseDocument
from app.services import version_similarity
from app.services.version_similarity import (
    clause_overlap,
    fields_of,
    find_similar_contract,
)

ORG = "00000000-0000-0000-0000-000000000001"
MINE = "contract-mine"


def clause(raw_type, text="some clause wording here", version_id="v", order=0):
    return ClauseDocument(
        id=f"{version_id}-clause-{order}",
        organization_id=ORG,
        version_id=version_id,
        run_id=f"{version_id}-run",
        clause_order=order,
        raw_type=raw_type,
        category=None,
        text=text,
    )


def side(version_id, *raw_types):
    return [clause(t, version_id=version_id, order=i) for i, t in enumerate(raw_types)]


def version(contract_id, number=1, status=ProcessingStatus.DONE.value, run="run"):
    return {
        "id": f"{contract_id}-version-{number}",
        "versionNumber": number,
        "processingStatus": status,
        "currentClauseRunId": run,
    }


def summary(parties=None, law=None):
    fields = []
    if parties is not None:
        fields.append({"key": SummaryFieldKey.PARTIES.value, "value": parties})
    if law is not None:
        fields.append({"key": SummaryFieldKey.GOVERNING_LAW.value, "value": law})
    return {"fields": fields}


def test_identifying_fields_are_normalised(monkeypatch):
    monkeypatch.setattr(
        version_similarity,
        "get_summary_for_version",
        lambda org, vid: summary(parties="  Acme   Ltd.;  Northstar  ", law="New York"),
    )

    assert fields_of(ORG, "v1") == {
        "parties": "acme ltd.; northstar",
        "governing_law": "new york",
    }


def test_a_missing_summary_yields_no_fields(monkeypatch):
    monkeypatch.setattr(version_similarity, "get_summary_for_version", lambda org, vid: None)

    assert fields_of(ORG, "v1") == {}


def test_identical_clauses_overlap_completely():
    assert clause_overlap(side("a", "Termination", "Payment"), side("b", "Termination", "Payment")) == 1.0


def test_nothing_in_common_does_not_overlap():
    assert clause_overlap(side("a", "Termination"), side("b", "Insurance")) == 0.0


def test_an_empty_side_never_overlaps():
    assert clause_overlap([], side("b", "Termination")) == 0.0
    assert clause_overlap(side("a", "Termination"), []) == 0.0


def test_overlap_is_measured_against_the_smaller_side():
    # the later draft added clauses; the earlier one is still wholly inside it
    grown = side("b", "Termination", "Payment", "Insurance", "Notices")
    assert clause_overlap(side("a", "Termination", "Payment"), grown) == 1.0


def stub(monkeypatch, contracts, versions, clauses_by_version, fields_by_version=None):
    monkeypatch.setattr(
        version_similarity,
        "get_contracts_with_current_versions",
        lambda org: (contracts, versions),
    )
    monkeypatch.setattr(
        version_similarity,
        "clauses_of",
        lambda org, v: clauses_by_version.get(v["id"], []),
    )
    monkeypatch.setattr(
        version_similarity,
        "fields_of",
        lambda org, vid: (fields_by_version or {}).get(vid, {}),
    )


def test_a_renamed_and_edited_draft_is_recognised(monkeypatch):
    mine = version(MINE)
    theirs = version("contract-theirs", number=2)

    stub(
        monkeypatch,
        [{"id": "contract-theirs", "name": "Acme MSA"}],
        {"contract-theirs": theirs},
        {
            mine["id"]: side("a", "Termination", "Payment", "Notices"),
            theirs["id"]: side("b", "Termination", "Payment", "Notices"),
        },
        {
            mine["id"]: {"parties": "acme; northstar"},
            theirs["id"]: {"parties": "acme; northstar"},
        },
    )

    found = find_similar_contract(ORG, MINE, mine)

    assert found is not None
    assert found.contract_id == "contract-theirs"
    assert found.next_version == 3
    assert "100%" in found.reason
    assert "parties" in found.reason


def test_a_different_agreement_is_left_alone(monkeypatch):
    mine = version(MINE)
    theirs = version("contract-theirs")

    stub(
        monkeypatch,
        [{"id": "contract-theirs", "name": "Unrelated lease"}],
        {"contract-theirs": theirs},
        {
            mine["id"]: side("a", "Termination", "Payment", "Notices"),
            theirs["id"]: side("b", "Rent", "Repairs", "Deposit"),
        },
    )

    assert find_similar_contract(ORG, MINE, mine) is None


def test_a_contract_is_never_matched_against_itself(monkeypatch):
    mine = version(MINE)

    stub(
        monkeypatch,
        [{"id": MINE, "name": "Mine"}],
        {MINE: mine},
        {mine["id"]: side("a", "Termination", "Payment")},
    )

    assert find_similar_contract(ORG, MINE, mine) is None


def test_a_version_without_clauses_asks_nothing(monkeypatch):
    mine = version(MINE)

    stub(monkeypatch, [{"id": "contract-theirs", "name": "Acme"}], {}, {mine["id"]: []})

    assert find_similar_contract(ORG, MINE, mine) is None


def test_a_contract_still_processing_is_skipped(monkeypatch):
    mine = version(MINE)
    theirs = version("contract-theirs", status=ProcessingStatus.EXTRACTING.value)

    stub(
        monkeypatch,
        [{"id": "contract-theirs", "name": "Acme MSA"}],
        {"contract-theirs": theirs},
        {
            mine["id"]: side("a", "Termination", "Payment"),
            theirs["id"]: side("b", "Termination", "Payment"),
        },
    )

    assert find_similar_contract(ORG, MINE, mine) is None


def test_the_closest_contract_wins(monkeypatch):
    mine = version(MINE)
    near = version("contract-near")
    far = version("contract-far")

    stub(
        monkeypatch,
        [{"id": "contract-far", "name": "Far"}, {"id": "contract-near", "name": "Near"}],
        {"contract-far": far, "contract-near": near},
        {
            mine["id"]: side("a", "Termination", "Payment", "Notices", "Insurance"),
            far["id"]: side("f", "Termination", "Payment", "Rent", "Repairs"),
            near["id"]: side("n", "Termination", "Payment", "Notices", "Insurance"),
        },
    )

    found = find_similar_contract(ORG, MINE, mine)

    assert found is not None
    assert found.name == "Near"
