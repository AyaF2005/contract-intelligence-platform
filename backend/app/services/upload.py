import hashlib
from typing import Any
from uuid import uuid4

from azure.cosmos import exceptions
from fastapi import UploadFile

from app.core.cosmos import get_contracts_container
from app.data_access.contracts import get_versions_for_contract
from app.documents.enums import ContractStatus, JobStage, JobStatus, ProcessingStatus
from app.documents.shapes import ContractDocument, JobDocument, VersionDocument
from app.services.version_detection import without_revision_marks
from app.storage import build_key, get_storage

# must stay equal to MAX_FILE_SIZE_MB in frontend/src/lib/site-config.ts,
# otherwise the browser accepts files the API then rejects
MAX_UPLOAD_MB = 20
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
PDF_MAGIC = b"%PDF-"
CHUNK_SIZE = 1024 * 1024

# two uploads to one contract can work out the same next number, so the write is
# retried rather than trusted
VERSION_ATTEMPTS = 3


class UploadRejected(Exception):
    """File did not pass validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def inspect_upload(upload: UploadFile) -> tuple[str, int]:
    """Hash and check the file in one pass. Returns (sha256 hex, size in bytes)."""
    digest = hashlib.sha256()
    head = b""
    size = 0

    upload.file.seek(0)
    while chunk := upload.file.read(CHUNK_SIZE):
        if len(head) < len(PDF_MAGIC):
            head = (head + chunk)[: len(PDF_MAGIC)]
        size += len(chunk)
        if size > MAX_UPLOAD_BYTES:
            raise UploadRejected(f"File must be a PDF under {MAX_UPLOAD_MB} MB", 413)
        digest.update(chunk)

    if size == 0:
        raise UploadRejected("File is empty")
    if head != PDF_MAGIC:
        # a name ending in .pdf proves nothing
        raise UploadRejected("File must be a PDF")

    upload.file.seek(0)
    return digest.hexdigest(), size


def contract_name(filename: str | None) -> str:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    stem = (name.rsplit(".", 1)[0] if "." in name else name).strip()

    # a contract outlives the draft it was first uploaded from, so "MSA_v1"
    # names it badly once v2 is in. Keep the original where stripping empties it.
    named = without_revision_marks(stem) or stem

    return (named or "Untitled contract")[:255]


def version_id_for(contract_id: str, version_number: int) -> str:
    """A version's place in its contract, which is also what keeps its id unique."""
    return f"{contract_id}-version-{version_number}"


def store_upload(
    user: dict[str, Any],
    upload: UploadFile,
    file_hash: str,
    size: int,
) -> tuple[ContractDocument, VersionDocument, JobDocument]:
    organization_id = user["organizationId"]
    contract_id = str(uuid4())
    version_id = version_id_for(contract_id, 1)
    filename = upload.filename or "upload.pdf"
    key = build_key(organization_id, contract_id, version_id, filename)
    storage = get_storage()

    contract = ContractDocument(
        id=contract_id,
        organization_id=organization_id,
        name=contract_name(filename),
        status=ContractStatus.UPLOADED,
        created_by=user["id"],
    )
    version = VersionDocument(
        id=version_id,
        organization_id=organization_id,
        contract_id=contract_id,
        file_name=filename,
        file_path=key,
        file_url=storage.location_for(key),
        file_type="application/pdf",
        file_size_bytes=size,
        file_hash=file_hash,
        processing_status=ProcessingStatus.PENDING,
        uploaded_by=user["id"],
    )
    job = JobDocument(
        id=str(uuid4()),
        organization_id=organization_id,
        version_id=version_id,
        stage=JobStage.UPLOAD,
        status=JobStatus.PENDING,
    )

    container = get_contracts_container()
    # one batch, so a contract can never exist without its version and job
    container.execute_item_batch(
        batch_operations=[
            ("create", (contract.to_item(),)),
            ("create", (version.to_item(),)),
            ("create", (job.to_item(),)),
        ],
        partition_key=organization_id,
    )

    try:
        storage.save(key, upload.file)
    except Exception as exc:
        # the batch is already committed, so say the job failed rather than leave
        # it pending against a file that was never written
        job.status = JobStatus.FAILED
        job.error_message = "The uploaded file could not be stored."
        container.upsert_item(job.to_item())
        raise UploadRejected("The uploaded file could not be stored.", 500) from exc

    return contract, version, job


def store_version(
    user: dict[str, Any],
    contract: dict[str, Any],
    upload: UploadFile,
    file_hash: str,
    size: int,
) -> tuple[VersionDocument, JobDocument]:
    """
    Adds an uploaded file to an existing contract as its next version.

    The version's id carries its number, so two uploads racing for the same
    number cannot both take it -- the second batch is rejected whole and retried
    against the numbering as it then stands.
    """
    organization_id = contract["organizationId"]
    contract_id = contract["id"]
    filename = upload.filename or "upload.pdf"
    storage = get_storage()
    container = get_contracts_container()

    for attempt in range(VERSION_ATTEMPTS):
        version_number = next_version_number(organization_id, contract_id)
        version_id = version_id_for(contract_id, version_number)
        key = build_key(organization_id, contract_id, version_id, filename)

        version = VersionDocument(
            id=version_id,
            organization_id=organization_id,
            contract_id=contract_id,
            version_number=version_number,
            file_name=filename,
            file_path=key,
            file_url=storage.location_for(key),
            file_type="application/pdf",
            file_size_bytes=size,
            file_hash=file_hash,
            processing_status=ProcessingStatus.PENDING,
            uploaded_by=user["id"],
        )
        job = JobDocument(
            id=str(uuid4()),
            organization_id=organization_id,
            version_id=version_id,
            stage=JobStage.UPLOAD,
            status=JobStatus.PENDING,
        )

        try:
            # one batch, so a version can never exist without the job that tracks it
            container.execute_item_batch(
                batch_operations=[
                    ("create", (version.to_item(),)),
                    ("create", (job.to_item(),)),
                ],
                partition_key=organization_id,
            )
            break
        except exceptions.CosmosBatchOperationError:
            if attempt == VERSION_ATTEMPTS - 1:
                raise UploadRejected("Could not add this version. Please try again.", 409) from None

    try:
        storage.save(key, upload.file)
    except Exception as exc:
        job.status = JobStatus.FAILED
        job.error_message = "The uploaded file could not be stored."
        container.upsert_item(job.to_item())
        raise UploadRejected("The uploaded file could not be stored.", 500) from exc

    return version, job


def next_version_number(organization_id: str, contract_id: str) -> int:
    versions = get_versions_for_contract(organization_id, contract_id)
    return max((version["versionNumber"] for version in versions), default=0) + 1
