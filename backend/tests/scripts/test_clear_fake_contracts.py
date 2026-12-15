import hashlib
from types import SimpleNamespace

import pytest

from scripts import clear_fake_contracts as cleaner


def test_get_fixture_hashes_reads_only_pdf_files(
    tmp_path,
):
    first_pdf = tmp_path / "first.pdf"
    second_pdf = tmp_path / "second.pdf"
    ignored_file = tmp_path / "README.md"

    first_pdf.write_bytes(b"%PDF-first contract")
    second_pdf.write_bytes(b"%PDF-second contract")
    ignored_file.write_text(
        "Not a contract",
        encoding="utf-8",
    )

    hashes = cleaner.get_fixture_hashes(tmp_path)

    assert hashes == {
        hashlib.sha256(
            first_pdf.read_bytes()
        ).hexdigest(),
        hashlib.sha256(
            second_pdf.read_bytes()
        ).hexdigest(),
    }


def test_get_fixture_hashes_requires_pdf_files(
    tmp_path,
):
    (tmp_path / "README.md").write_text(
        "No contracts here",
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="No PDF fixtures",
    ):
        cleaner.get_fixture_hashes(tmp_path)


def test_build_cleanup_plan_keeps_complete_real_contract_group():
    documents = [
        {
            "id": "organization-1",
            "type": "organization",
        },
        {
            "id": "real-contract",
            "type": "contract",
            "name": "Real contract",
        },
        {
            "id": "real-version-1",
            "type": "version",
            "contractId": "real-contract",
            "fileHash": "real-fixture-hash",
        },
        {
            "id": "real-version-2",
            "type": "version",
            "contractId": "real-contract",
            "fileHash": "different-hash",
        },
        {
            "id": "real-job",
            "type": "job",
            "versionId": "real-version-2",
        },
        {
            "id": "fake-contract",
            "type": "contract",
            "name": "Fake contract",
        },
        {
            "id": "fake-version",
            "type": "version",
            "contractId": "fake-contract",
            "fileHash": "fake-hash",
        },
        {
            "id": "fake-job",
            "type": "job",
            "versionId": "fake-version",
        },
    ]

    plan = cleaner.build_cleanup_plan(
        documents,
        {"real-fixture-hash"},
    )

    assert [item["id"] for item in plan.contracts] == [
        "fake-contract",
    ]
    assert [item["id"] for item in plan.versions] == [
        "fake-version",
    ]
    assert [item["id"] for item in plan.jobs] == [
        "fake-job",
    ]


def test_clear_fake_contracts_dry_run_does_not_delete(
    tmp_path,
    monkeypatch,
):
    documents = [
        {
            "id": "fake-contract",
            "type": "contract",
            "name": "Fake contract",
        },
        {
            "id": "fake-version",
            "type": "version",
            "contractId": "fake-contract",
            "fileHash": "fake-hash",
        },
        {
            "id": "fake-job",
            "type": "job",
            "versionId": "fake-version",
        },
    ]
    executed_plans = []

    monkeypatch.setattr(
        cleaner,
        "get_fixture_hashes",
        lambda fixtures_dir: {"real-fixture-hash"},
    )
    monkeypatch.setattr(
        cleaner,
        "get_cleanup_documents",
        lambda organization_id: documents,
    )
    monkeypatch.setattr(
        cleaner,
        "execute_cleanup_plan",
        lambda organization_id, plan: executed_plans.append(plan),
    )

    plan = cleaner.clear_fake_contracts(
        "organization-1",
        tmp_path,
        confirm=False,
    )

    assert [item["id"] for item in plan.contracts] == [
        "fake-contract",
    ]
    assert executed_plans == []


def test_clear_fake_contracts_confirm_executes_plan(
    tmp_path,
    monkeypatch,
):
    documents = [
        {
            "id": "fake-contract",
            "type": "contract",
            "name": "Fake contract",
        },
        {
            "id": "fake-version",
            "type": "version",
            "contractId": "fake-contract",
            "fileHash": "fake-hash",
        },
    ]
    executed_plans = []

    monkeypatch.setattr(
        cleaner,
        "get_fixture_hashes",
        lambda fixtures_dir: {"real-fixture-hash"},
    )
    monkeypatch.setattr(
        cleaner,
        "get_cleanup_documents",
        lambda organization_id: documents,
    )
    monkeypatch.setattr(
        cleaner,
        "execute_cleanup_plan",
        lambda organization_id, plan: executed_plans.append(plan),
    )

    plan = cleaner.clear_fake_contracts(
        "organization-1",
        tmp_path,
        confirm=True,
    )

    assert executed_plans == [plan]


def test_execute_cleanup_plan_deletes_children_before_parents(
    monkeypatch,
):
    organization_id = "organization-1"
    events = []

    container = SimpleNamespace(
        delete_item=lambda item, partition_key: events.append(
            (
                "document",
                item,
                partition_key,
            )
        )
    )

    monkeypatch.setattr(
        cleaner,
        "get_contracts_container",
        lambda: container,
    )
    monkeypatch.setattr(
        cleaner,
        "delete_chunks_for_version",
        lambda org_id, version_id: events.append(
            (
                "chunks",
                version_id,
                org_id,
            )
        ),
    )

    plan = cleaner.CleanupPlan(
        contracts=[
            {
                "id": "contract-1",
            }
        ],
        versions=[
            {
                "id": "version-1",
            }
        ],
        jobs=[
            {
                "id": "job-1",
            }
        ],
    )

    cleaner.execute_cleanup_plan(
        organization_id,
        plan,
    )

    assert events == [
        (
            "chunks",
            "version-1",
            organization_id,
        ),
        (
            "document",
            "job-1",
            organization_id,
        ),
        (
            "document",
            "version-1",
            organization_id,
        ),
        (
            "document",
            "contract-1",
            organization_id,
        ),
    ]


def test_get_cleanup_documents_uses_organization_partition(
    monkeypatch,
):
    organization_id = "organization-1"
    documents = [
        {
            "id": "contract-1",
            "type": "contract",
        }
    ]
    calls = []

    def query_items(**kwargs):
        calls.append(kwargs)
        return documents

    container = SimpleNamespace(
        query_items=query_items,
    )

    monkeypatch.setattr(
        cleaner,
        "get_contracts_container",
        lambda: container,
    )

    result = cleaner.get_cleanup_documents(
        organization_id,
    )

    assert result == documents
    assert len(calls) == 1

    call = calls[0]

    assert call["partition_key"] == organization_id
    assert {
        parameter["value"]
        for parameter in call["parameters"]
    } == {
        "contract",
        "version",
        "job",
    }


def test_request_confirmation_accepts_exact_phrase(
    monkeypatch,
):
    monkeypatch.setattr(
        "builtins.input",
        lambda prompt: cleaner.CONFIRMATION_TEXT,
    )

    assert cleaner.request_confirmation() is True


def test_request_confirmation_rejects_wrong_phrase(
    monkeypatch,
):
    monkeypatch.setattr(
        "builtins.input",
        lambda prompt: "yes",
    )

    assert cleaner.request_confirmation() is False


def test_main_cancels_before_cleanup_when_phrase_is_wrong(
    monkeypatch,
    capsys,
):
    cleanup_calls = []

    monkeypatch.setattr(
        cleaner,
        "parse_args",
        lambda: SimpleNamespace(confirm=True),
    )
    monkeypatch.setattr(
        cleaner,
        "request_confirmation",
        lambda: False,
    )
    monkeypatch.setattr(
        cleaner,
        "clear_fake_contracts",
        lambda organization_id, confirm: cleanup_calls.append(
            (
                organization_id,
                confirm,
            )
        ),
    )

    cleaner.main()

    assert cleanup_calls == []
    assert "Cleanup cancelled" in capsys.readouterr().out


def test_main_reports_cosmos_connection_error(
    monkeypatch,
):
    monkeypatch.setattr(
        cleaner,
        "parse_args",
        lambda: SimpleNamespace(confirm=False),
    )

    def fail_to_connect(
        organization_id,
        *,
        confirm,
    ):
        raise cleaner.ServiceRequestError(
            "Cosmos is unavailable"
        )

    monkeypatch.setattr(
        cleaner,
        "clear_fake_contracts",
        fail_to_connect,
    )

    with pytest.raises(
        SystemExit,
        match="Could not connect to Cosmos DB",
    ):
        cleaner.main()