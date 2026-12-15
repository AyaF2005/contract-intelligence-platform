from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import app.api.routes.contracts as routes
from app.main import app
from app.storage.base import ObjectNotFoundError, StorageNotConfiguredError

ORG = "00000000-0000-0000-0000-000000000001"


class FakeStorage:
    """Stands in for the real storage backend. Records the key it was asked
    for, returns a fixed URL or raises an error, whichever the test sets up."""

    def __init__(self, url=None, error=None):
        self.last_key = None
        self.last_expires_in = None
        self.last_download_filename = None
        self._url = url
        self._error = error

    def url_for(self, key, expires_in=600, download_filename=None):
        self.last_key = key
        self.last_download_filename = download_filename
        self.last_expires_in = expires_in
        if self._error:
            raise self._error
        return self._url


@pytest.fixture
def client():
    """Contract/version lookups and storage are all stubbed, nothing here reaches Cosmos or Azure."""
    original_contract = routes.get_contract_by_id
    original_version = routes.get_current_version_for_contract
    original_storage = routes.get_storage

    def _client(contract=None, version=None, storage=None):
        routes.get_contract_by_id = lambda org, contract_id: contract
        routes.get_current_version_for_contract = lambda org, contract_id: version
        routes.get_storage = lambda: storage or FakeStorage()
        return TestClient(app)

    yield _client

    routes.get_contract_by_id = original_contract
    routes.get_current_version_for_contract = original_version
    routes.get_storage = original_storage


def get_document_url(test_client, contract_id=None, download=False):
    suffix = "?download=true" if download else ""
    return test_client.get(f"/api/contracts/{contract_id or uuid4()}/document-url{suffix}")


def test_returns_a_url_and_expiry(client):
    storage = FakeStorage(url="https://example.blob.core.windows.net/contracts/org/contract/v1/file.pdf?sig=abc")
    body = get_document_url(
        client(contract={"id": "c"}, version={"id": "v", "filePath": "org/contract/v1/file.pdf"}, storage=storage)
    ).json()

    assert body["url"] == storage._url
    assert body["expires_at"]


def test_passes_the_stored_file_path_to_storage(client):
    storage = FakeStorage(url="https://example.com/file.pdf")
    get_document_url(
        client(contract={"id": "c"}, version={"id": "v", "filePath": "org/contract/v1/file.pdf"}, storage=storage)
    )

    assert storage.last_key == "org/contract/v1/file.pdf"


def test_uses_a_ten_minute_expiry(client):
    storage = FakeStorage(url="https://example.com/file.pdf")
    get_document_url(
        client(contract={"id": "c"}, version={"id": "v", "filePath": "org/contract/v1/file.pdf"}, storage=storage)
    )

    assert storage.last_expires_in == 600


def test_an_unknown_contract_is_a_404(client):
    response = get_document_url(client(contract=None))
    assert response.status_code == 404
    assert response.json()["detail"] == "Contract not found"


def test_a_contract_with_no_version_is_a_404(client):
    response = get_document_url(client(contract={"id": "c"}, version=None))
    assert response.status_code == 404
    assert response.json()["detail"] == "Current contract version not found"


def test_a_version_with_no_file_path_is_a_404(client):
    response = get_document_url(client(contract={"id": "c"}, version={"id": "v"}))
    assert response.status_code == 404
    assert response.json()["detail"] == "Original document not found"


def test_a_missing_blob_is_a_404(client):
    storage = FakeStorage(error=ObjectNotFoundError("org/contract/v1/file.pdf"))
    response = get_document_url(
        client(contract={"id": "c"}, version={"id": "v", "filePath": "org/contract/v1/file.pdf"}, storage=storage)
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Original document not found"


def test_an_unconfigured_backend_is_a_503(client):
    storage = FakeStorage(error=StorageNotConfiguredError("AZURE_STORAGE_CONNECTION_STRING is empty."))
    response = get_document_url(
        client(contract={"id": "c"}, version={"id": "v", "filePath": "org/contract/v1/file.pdf"}, storage=storage)
    )
    assert response.status_code == 503


def test_a_malformed_contract_id_is_rejected(client):
    response = client(contract={"id": "c"}, version={"id": "v"}).get("/api/contracts/not-a-uuid/document-url")
    assert response.status_code == 422


def test_no_download_filename_by_default(client):
    storage = FakeStorage(url="https://example.com/file.pdf")
    get_document_url(
        client(
            contract={"id": "c", "name": "Test Contract"},
            version={"id": "v", "filePath": "org/contract/v1/file.pdf"},
            storage=storage,
        )
    )
    assert storage.last_download_filename is None


def test_download_true_passes_a_filename_built_from_the_contract_name(client):
    storage = FakeStorage(url="https://example.com/file.pdf")
    get_document_url(
        client(
            contract={"id": "c", "name": "Test Contract"},
            version={"id": "v", "filePath": "org/contract/v1/file.pdf"},
            storage=storage,
        ),
        download=True,
    )
    assert storage.last_download_filename == "Test Contract.pdf"
