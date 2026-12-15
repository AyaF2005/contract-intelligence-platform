import pytest

import scripts.reprocess as reprocess_script
from app.documents.enums import ContractStatus, ProcessingStatus
from app.services.processing import contract_status_for

ORG = "00000000-0000-0000-0000-000000000001"


def contract(contract_id, status):
    return {"id": contract_id, "type": "contract", "organizationId": ORG,
            "name": f"Contract {contract_id}", "status": status}


@pytest.fixture
def wire(monkeypatch):
    """Points the script at fixed data, so nothing here reaches Cosmos."""
    written = []
    monkeypatch.setattr(
        reprocess_script,
        "set_contract_status",
        lambda org, contract_id, status: written.append((contract_id, status)),
    )

    def setup(contracts, versions):
        monkeypatch.setattr(reprocess_script, "get_contracts", lambda org: contracts)
        monkeypatch.setattr(
            reprocess_script,
            "get_current_version_for_contract",
            lambda org, cid: versions.get(cid),
        )
        return written

    return setup


@pytest.mark.parametrize(
    ("processing_status", "expected"),
    [
        (ProcessingStatus.DONE, ContractStatus.READY),
        (ProcessingStatus.EXTRACTING, ContractStatus.PROCESSING),
        (ProcessingStatus.FAILED, ContractStatus.UPLOADED),
        (ProcessingStatus.PENDING, ContractStatus.UPLOADED),
    ],
)
def test_the_status_follows_the_version(processing_status, expected):
    assert contract_status_for(processing_status) is expected


def test_a_processed_contract_is_corrected_to_ready(wire):
    written = wire(
        [contract("c1", "uploaded")],
        {"c1": {"id": "v1", "processingStatus": "done"}},
    )

    changed = reprocess_script.fix_contract_statuses(ORG)

    assert changed == 1
    assert written == [("c1", ContractStatus.READY)]


def test_a_contract_already_correct_is_left_alone(wire):
    written = wire(
        [contract("c1", "ready")],
        {"c1": {"id": "v1", "processingStatus": "done"}},
    )

    changed = reprocess_script.fix_contract_statuses(ORG)

    assert changed == 0
    assert written == []


def test_a_failed_contract_is_not_marked_ready(wire):
    written = wire(
        [contract("c1", "processing")],
        {"c1": {"id": "v1", "processingStatus": "failed"}},
    )

    reprocess_script.fix_contract_statuses(ORG)

    assert written == [("c1", ContractStatus.UPLOADED)]


def test_a_contract_with_no_version_is_skipped(wire):
    written = wire([contract("c1", "uploaded")], {})

    changed = reprocess_script.fix_contract_statuses(ORG)

    assert changed == 0
    assert written == []


def test_only_the_contracts_that_need_it_are_written(wire):
    written = wire(
        [contract("c1", "uploaded"), contract("c2", "ready"), contract("c3", "uploaded")],
        {
            "c1": {"id": "v1", "processingStatus": "done"},
            "c2": {"id": "v2", "processingStatus": "done"},
            "c3": {"id": "v3", "processingStatus": "failed"},
        },
    )

    changed = reprocess_script.fix_contract_statuses(ORG)

    assert changed == 1
    assert [cid for cid, _ in written] == ["c1"]


def test_a_version_with_an_unknown_status_is_skipped_not_crashed(wire):
    # these are old documents, so a value we do not recognise must not stop the run
    written = wire(
        [contract("c1", "uploaded"), contract("c2", "uploaded")],
        {
            "c1": {"id": "v1", "processingStatus": "something-else"},
            "c2": {"id": "v2", "processingStatus": "done"},
        },
    )

    changed = reprocess_script.fix_contract_statuses(ORG)

    assert changed == 1
    assert [cid for cid, _ in written] == ["c2"]


def test_a_version_missing_its_status_is_skipped(wire):
    written = wire([contract("c1", "uploaded")], {"c1": {"id": "v1"}})

    assert reprocess_script.fix_contract_statuses(ORG) == 0
    assert written == []


def test_a_contract_missing_its_status_is_still_corrected(wire):
    old = {"id": "c1", "type": "contract", "organizationId": ORG, "name": "Old"}
    written = wire([old], {"c1": {"id": "v1", "processingStatus": "done"}})

    reprocess_script.fix_contract_statuses(ORG)

    assert written == [("c1", ContractStatus.READY)]


def test_a_contract_with_no_name_does_not_break_the_log(wire):
    nameless = {"id": "c1", "type": "contract", "organizationId": ORG, "status": "uploaded"}
    written = wire([nameless], {"c1": {"id": "v1", "processingStatus": "done"}})

    reprocess_script.fix_contract_statuses(ORG)

    assert written == [("c1", ContractStatus.READY)]


def test_one_unreadable_contract_does_not_stop_the_rest(wire, monkeypatch):
    # set_contract_status validates the whole document, so a damaged one raises.
    # a repair script must carry on, or it leaves the database half corrected.
    written = wire(
        [contract("c1", "uploaded"), contract("c2", "uploaded")],
        {
            "c1": {"id": "v1", "processingStatus": "done"},
            "c2": {"id": "v2", "processingStatus": "done"},
        },
    )

    def explode_on_first(org, contract_id, status):
        if contract_id == "c1":
            raise ValueError("document will not validate")
        written.append((contract_id, status))

    monkeypatch.setattr(reprocess_script, "set_contract_status", explode_on_first)

    changed = reprocess_script.fix_contract_statuses(ORG)

    assert changed == 1
    assert [cid for cid, _ in written] == ["c2"]


def test_nothing_is_extracted_again(wire, monkeypatch):
    # the whole point of --fix-status: repair the field without redoing the work
    called = []
    monkeypatch.setattr(reprocess_script, "process_version",
                        lambda org, vid: called.append(vid))
    monkeypatch.setattr(reprocess_script, "delete_chunks_for_version",
                        lambda org, vid: called.append(vid))
    wire([contract("c1", "uploaded")], {"c1": {"id": "v1", "processingStatus": "done"}})

    reprocess_script.fix_contract_statuses(ORG)

    assert called == []
