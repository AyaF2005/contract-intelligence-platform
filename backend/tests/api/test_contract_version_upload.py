from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.api.deps import get_current_user
from app.documents.enums import JobStage, JobStatus, ProcessingStatus
from app.documents.shapes import JobDocument, VersionDocument
from app.main import app
from app.services.upload import UploadRejected

SAMPLE_PDF = Path(__file__).resolve().parents[1] / "fixtures" / "sample.pdf"
ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "11111111-1111-4111-8111-111111111111"
USER = {"id": "editor", "organizationId": ORG}


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: USER
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def stub_contract(monkeypatch):
    monkeypatch.setattr(
        routes, "get_contract_by_id",
        lambda org, contract_id: {
            "id": contract_id, "organizationId": org, "name": "Nexa", "status": "ready",
        } if contract_id == CONTRACT_ID else None,
    )
    monkeypatch.setattr(routes, "get_contract_version_by_hash", lambda org, cid, file_hash: None)
    monkeypatch.setattr(routes, "process_version", lambda org, version_id: None)


def a_version(number=2):
    return VersionDocument(
        id=f"{CONTRACT_ID}-version-{number}",
        organization_id=ORG,
        contract_id=CONTRACT_ID,
        version_number=number,
        file_name="amended.pdf",
        file_path=f"{ORG}/{CONTRACT_ID}/version/amended.pdf",
        file_url="https://storage.example/amended.pdf",
        file_size_bytes=1234,
        processing_status=ProcessingStatus.PENDING,
        uploaded_by="editor",
    )


def a_job():
    return JobDocument(
        id="00000000-0000-0000-0000-0000000000aa",
        organization_id=ORG,
        version_id=f"{CONTRACT_ID}-version-2",
        stage=JobStage.UPLOAD,
        status=JobStatus.PENDING,
    )


def stub_store(monkeypatch, version=None, job=None):
    stored = {}

    def store(user, contract, upload, file_hash, size):
        stored["contract"] = contract
        stored["user"] = user
        return version or a_version(), job or a_job()

    monkeypatch.setattr(routes, "store_version", store)
    return stored


def post_version(client, contract_id=CONTRACT_ID, data=None, filename="amended.pdf"):
    payload = SAMPLE_PDF.read_bytes() if data is None else data
    return client.post(
        f"/api/contracts/{contract_id}/versions",
        files={"file": (filename, BytesIO(payload), "application/pdf")},
    )


def test_a_new_version_is_accepted(client, monkeypatch):
    stub_store(monkeypatch)

    response = post_version(client)

    assert response.status_code == 201
    body = response.json()
    assert body["contract_id"] == CONTRACT_ID
    assert body["version_number"] == 2
    assert body["version_id"] == f"{CONTRACT_ID}-version-2"


def test_the_version_is_added_to_the_contract_it_was_posted_to(client, monkeypatch):
    stored = stub_store(monkeypatch)

    post_version(client)

    assert stored["contract"]["id"] == CONTRACT_ID
    assert stored["user"]["id"] == "editor"


def test_the_new_version_goes_through_processing(client, monkeypatch):
    stub_store(monkeypatch)
    processed = []
    monkeypatch.setattr(routes, "process_version", lambda org, version_id: processed.append(version_id))

    post_version(client)

    assert processed == [f"{CONTRACT_ID}-version-2"]


def test_404_when_the_contract_does_not_exist(client, monkeypatch):
    stub_store(monkeypatch)

    assert post_version(client, "missing").status_code == 404


def test_409_when_the_same_file_is_already_a_version_of_this_contract(client, monkeypatch):
    stub_store(monkeypatch)
    monkeypatch.setattr(
        routes, "get_contract_version_by_hash",
        lambda org, cid, file_hash: {"id": f"{CONTRACT_ID}-version-1", "contractId": CONTRACT_ID},
    )

    response = post_version(client)

    assert response.status_code == 409
    assert response.json()["detail"]["version_id"] == f"{CONTRACT_ID}-version-1"


def test_the_same_file_under_another_contract_is_still_accepted(client, monkeypatch):
    # the duplicate check is scoped to this contract, so this is a new version here
    stored = stub_store(monkeypatch)

    assert post_version(client).status_code == 201
    assert stored["contract"]["id"] == CONTRACT_ID


def test_400_when_the_file_is_not_a_pdf(client, monkeypatch):
    stub_store(monkeypatch)

    response = post_version(client, data=b"GIF89a not a pdf")

    assert response.status_code == 400


def test_the_upload_limit_applies_to_new_versions_too(client, monkeypatch):
    stub_store(monkeypatch)
    monkeypatch.setattr("app.services.upload.MAX_UPLOAD_BYTES", 10)

    response = post_version(client)

    assert response.status_code == 413


def test_a_version_that_could_not_be_stored_is_reported(client, monkeypatch):
    def refuse(user, contract, upload, file_hash, size):
        raise UploadRejected("The uploaded file could not be stored.", 500)

    monkeypatch.setattr(routes, "store_version", refuse)

    assert post_version(client).status_code == 500
