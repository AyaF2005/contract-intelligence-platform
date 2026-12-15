import pytest

import app.services.contract_deletion as deletion

ORG = "org-1"
CONTRACT_ID = "contract-1"
USER_ID = "editor-1"

VERSIONS = [
    {
        "id": "version-1",
        "contractId": CONTRACT_ID,
        "filePath": "org-1/contract-1/version-1/file1.pdf",
    },
    {
        "id": "version-2",
        "contractId": CONTRACT_ID,
        "filePath": "org-1/contract-1/version-2/file2.pdf",
    },
]


def test_hard_delete_contract_success(monkeypatch):
    calls = []

    monkeypatch.setattr(
        deletion,
        "get_contract_by_id",
        lambda organization_id, contract_id: {"id": CONTRACT_ID},
    )
    monkeypatch.setattr(
        deletion,
        "get_versions_for_contract",
        lambda organization_id, contract_id: VERSIONS,
    )

    monkeypatch.setattr(
        deletion,
        "record_contract_deletion_audit",
        lambda organization_id, contract_id, deleted_by:
            calls.append("audit"),
    )
    monkeypatch.setattr(
        deletion,
        "delete_documents_for_versions",
        lambda organization_id, version_ids:
            calls.append("chunks"),
    )
    monkeypatch.setattr(
        deletion,
        "delete_contract_child_documents",
        lambda organization_id, contract_id, version_ids:
            calls.append("children"),
    )
    monkeypatch.setattr(
        deletion,
        "delete_versions_for_contract",
        lambda organization_id, contract_id:
            calls.append("versions"),
    )
    monkeypatch.setattr(
        deletion,
        "delete_contract_record",
        lambda organization_id, contract_id:
            calls.append("contract"),
    )

    class FakeStorage:
        def delete(self, key):
            calls.append(f"blob:{key}")

    monkeypatch.setattr(
        deletion,
        "get_storage",
        lambda: FakeStorage(),
    )

    deletion.hard_delete_contract(
        ORG,
        CONTRACT_ID,
        USER_ID,
    )

    assert calls == [
        "audit",
        "chunks",
        "children",
        "blob:org-1/contract-1/version-1/file1.pdf",
        "blob:org-1/contract-1/version-2/file2.pdf",
        "versions",
        "contract",
    ]

def test_hard_delete_can_retry_after_partial_failure(monkeypatch):
    contract_exists = True
    blob_attempts = 0
    calls = []

    def get_contract(organization_id, contract_id):
        if contract_exists:
            return {"id": CONTRACT_ID}
        return None

    monkeypatch.setattr(
        deletion,
        "get_contract_by_id",
        get_contract,
    )

    monkeypatch.setattr(
        deletion,
        "get_versions_for_contract",
        lambda organization_id, contract_id: VERSIONS,
    )

    monkeypatch.setattr(
        deletion,
        "record_contract_deletion_audit",
        lambda organization_id, contract_id, deleted_by:
            calls.append("audit"),
    )

    monkeypatch.setattr(
        deletion,
        "delete_documents_for_versions",
        lambda organization_id, version_ids:
            calls.append("chunks"),
    )

    monkeypatch.setattr(
        deletion,
        "delete_contract_child_documents",
        lambda organization_id, contract_id, version_ids:
            calls.append("children"),
    )

    monkeypatch.setattr(
        deletion,
        "delete_versions_for_contract",
        lambda organization_id, contract_id:
            calls.append("versions"),
    )

    def delete_contract_record(organization_id, contract_id):
        nonlocal contract_exists
        contract_exists = False
        calls.append("contract")

    monkeypatch.setattr(
        deletion,
        "delete_contract_record",
        delete_contract_record,
    )

    class FakeStorage:
        def delete(self, key):
            nonlocal blob_attempts
            blob_attempts += 1

            # Simulate a failure during the first request.
            if blob_attempts == 1:
                raise RuntimeError("temporary storage failure")

            calls.append(f"blob:{key}")

    storage = FakeStorage()

    monkeypatch.setattr(
        deletion,
        "get_storage",
        lambda: storage,
    )

    # First attempt fails after Cosmos children were already cleaned.
    with pytest.raises(RuntimeError, match="temporary storage failure"):
        deletion.hard_delete_contract(
            ORG,
            CONTRACT_ID,
            USER_ID,
        )

    # Contract was deliberately NOT deleted.
    assert contract_exists is True

    # Retry should finish normally.
    deletion.hard_delete_contract(
        ORG,
        CONTRACT_ID,
        USER_ID,
    )

    assert contract_exists is False
    assert "versions" in calls
    assert "contract" in calls