from io import BytesIO
from pathlib import Path

import pytest
from azure.cosmos import exceptions
from fastapi import UploadFile

from app.services import upload as upload_service
from app.services.upload import UploadRejected, inspect_upload, store_version, version_id_for

SAMPLE_PDF = Path(__file__).resolve().parents[1] / "fixtures" / "sample.pdf"
ORG = "org-1"
CONTRACT = {"id": "contract-1", "organizationId": ORG, "name": "Nexa Services Agreement"}
USER = {"id": "editor", "organizationId": ORG}


class FakeStorage:
    def __init__(self):
        self.saved = None

    def location_for(self, key):
        return f"https://storage.example/contracts/{key}"

    def save(self, key, source):
        self.saved = (key, source.read())
        return key


class FakeContainer:
    """Accepts batches, or rejects the first few the way Cosmos does on a taken id."""

    def __init__(self, failures=0):
        self.failures = failures
        self.batches = []
        self.upserted = []

    def execute_item_batch(self, batch_operations, partition_key):
        self.batches.append((list(batch_operations), partition_key))
        if self.failures > 0:
            self.failures -= 1
            raise exceptions.CosmosBatchOperationError(
                error_index=0, headers={}, status_code=409,
                message="conflict", operation_responses=[],
            )

    def upsert_item(self, item):
        self.upserted.append(item)


@pytest.fixture
def uploading(monkeypatch):
    """store_version with storage, Cosmos and the existing versions all stubbed."""
    def setup(existing_numbers=(1,), failures=0):
        storage = FakeStorage()
        container = FakeContainer(failures)
        monkeypatch.setattr(upload_service, "get_storage", lambda: storage)
        monkeypatch.setattr(upload_service, "get_contracts_container", lambda: container)
        monkeypatch.setattr(
            upload_service, "get_versions_for_contract",
            lambda org, contract_id: [{"versionNumber": number} for number in existing_numbers],
        )
        return storage, container

    return setup


def an_upload(filename="amended.pdf"):
    upload = UploadFile(file=BytesIO(SAMPLE_PDF.read_bytes()), filename=filename)
    file_hash, size = inspect_upload(upload)
    return upload, file_hash, size


def store(existing_numbers=(1,), failures=0, uploading=None, filename="amended.pdf"):
    storage, container = uploading(existing_numbers, failures)
    upload, file_hash, size = an_upload(filename)
    version, job = store_version(USER, CONTRACT, upload, file_hash, size)
    return version, job, storage, container


def test_the_next_version_follows_the_one_before_it(uploading):
    version, _, _, _ = store(existing_numbers=(1,), uploading=uploading)

    assert version.version_number == 2


def test_numbering_continues_from_the_highest_version_so_far(uploading):
    version, _, _, _ = store(existing_numbers=(1, 2, 3), uploading=uploading)

    assert version.version_number == 4


def test_a_contract_with_no_versions_yet_starts_at_one(uploading):
    version, _, _, _ = store(existing_numbers=(), uploading=uploading)

    assert version.version_number == 1


def test_the_version_belongs_to_the_contract_it_was_added_to(uploading):
    version, _, _, _ = store(uploading=uploading)

    assert version.contract_id == "contract-1"
    assert version.organization_id == ORG
    assert version.uploaded_by == "editor"


def test_the_version_id_carries_its_number(uploading):
    version, _, _, _ = store(existing_numbers=(1, 2), uploading=uploading)

    # Cosmos rejects a second create on the same id, so a number is taken once
    assert version.id == version_id_for("contract-1", 3)


def test_the_version_and_its_job_are_written_together(uploading):
    version, job, _, container = store(uploading=uploading)

    operations, partition_key = container.batches[0]
    assert partition_key == ORG
    assert [kind for kind, _ in operations] == ["create", "create"]
    assert job.version_id == version.id


def test_the_file_is_stored_under_the_new_version(uploading):
    version, _, storage, _ = store(uploading=uploading)

    assert storage.saved[0] == version.file_path
    assert version.file_path.startswith(f"{ORG}/contract-1/{version.id}")
    assert version.file_url.endswith(version.file_path)


def test_the_new_version_starts_unprocessed(uploading):
    version, job, _, _ = store(uploading=uploading)

    assert version.processing_status.value == "pending"
    assert job.status.value == "pending"


def test_a_version_that_lost_the_race_takes_the_next_number(monkeypatch, uploading):
    _, container = uploading((1,), failures=1)
    # the first read sees one version, the retry also sees the winner's
    reads = [[{"versionNumber": 1}], [{"versionNumber": 1}, {"versionNumber": 2}]]
    monkeypatch.setattr(
        upload_service, "get_versions_for_contract", lambda org, contract_id: reads.pop(0)
    )

    upload, file_hash, size = an_upload()
    version, _ = store_version(USER, CONTRACT, upload, file_hash, size)

    assert len(container.batches) == 2
    assert version.version_number == 3


def test_a_version_that_keeps_losing_is_refused(uploading):
    storage, container = uploading((1,), failures=upload_service.VERSION_ATTEMPTS)
    upload, file_hash, size = an_upload()

    with pytest.raises(UploadRejected) as refused:
        store_version(USER, CONTRACT, upload, file_hash, size)

    assert refused.value.status_code == 409


def test_a_file_that_cannot_be_stored_fails_the_job(monkeypatch, uploading):
    storage, container = uploading((1,))

    def explode(key, source):
        raise OSError("disk full")

    monkeypatch.setattr(storage, "save", explode)
    upload, file_hash, size = an_upload()

    with pytest.raises(UploadRejected) as refused:
        store_version(USER, CONTRACT, upload, file_hash, size)

    assert refused.value.status_code == 500
    # the batch is already committed, so the job says why rather than sitting pending
    assert container.upserted[0]["status"] == "failed"
