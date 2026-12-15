import logging

from app.core.cosmos import get_contracts_container
from app.data_access.chunks import (
    get_chunks_for_version,
)
from app.data_access.contracts import (
    get_contract_by_id,
    get_job_for_version,
    get_version,
    set_contract_status,
)
from app.documents.enums import (
    ContractStatus,
    JobStage,
    ProcessingStatus,
)
from app.documents.shapes import (
    JobDocument,
    VersionDocument,
)
from app.services import job_tracking
from app.services.chunking import (
    chunk_text,
    save_chunks,
)
from app.services.classification import classify_and_save_contract_type
from app.services.clause_extraction import extract_and_save_clauses
from app.services.contract_dates import (
    extract_dates,
    save_contract_dates,
)
from app.services.embedding import embed_texts
from app.services.pages import page_text, save_pages
from app.services.risk_analysis import (
    analyze_and_store_version_risks,
)
from app.services.summary import generate_and_save_summary
from app.services.text_extraction import (
    CorruptPdfError,
    EncryptedPdfError,
    ExtractionResult,
    NoTextLayerError,
    extract_text,
)
from app.storage import (
    ObjectNotFoundError,
    get_storage,
)

logger = logging.getLogger(__name__)

SCANNED_PDF_MESSAGE = "This looks like a scanned PDF. Text extraction is not supported yet."
ENCRYPTED_PDF_MESSAGE = "This PDF is password protected, so it cannot be read."
CORRUPT_PDF_MESSAGE = "This PDF could not be read. It may be damaged."
MISSING_FILE_MESSAGE = "The uploaded file could not be found in storage."
UNEXPECTED_MESSAGE = "Processing failed unexpectedly. Please try again or contact support."

USER_FACING_ERRORS = {
    NoTextLayerError: SCANNED_PDF_MESSAGE,
    EncryptedPdfError: ENCRYPTED_PDF_MESSAGE,
    CorruptPdfError: CORRUPT_PDF_MESSAGE,
    ObjectNotFoundError: MISSING_FILE_MESSAGE,
}

CONTRACT_STATUS_BY_PROCESSING = {
    ProcessingStatus.PENDING: ContractStatus.UPLOADED,
    ProcessingStatus.EXTRACTING: ContractStatus.PROCESSING,
    ProcessingStatus.DONE: ContractStatus.READY,
    ProcessingStatus.FAILED: ContractStatus.UPLOADED,
}


def contract_status_for(
    processing_status: ProcessingStatus,
) -> ContractStatus:
    return CONTRACT_STATUS_BY_PROCESSING.get(
        processing_status,
        ContractStatus.UPLOADED,
    )


def process_version(
    organization_id: str,
    version_id: str,
) -> None:
    """Process one stored contract version end to end."""

    version = get_version(
        organization_id,
        version_id,
    )
    job = get_job_for_version(
        organization_id,
        version_id,
    )

    if version is None or job is None:
        logger.warning(
            "nothing to process for version %s",
            version_id,
        )
        return

    try:
        _run(version, job)
    except Exception as exc:
        logger.exception(
            "processing failed for version %s",
            version_id,
        )

        job_tracking.fail(
            job,
            message_for(exc),
        )

        _patch_version_status(
            version,
            ProcessingStatus.FAILED,
        )

        set_contract_status(
            version.organization_id,
            version.contract_id,
            contract_status_for(ProcessingStatus.FAILED),
        )


def _run(
    version: VersionDocument,
    job: JobDocument,
) -> None:
    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )

    set_contract_status(
        version.organization_id,
        version.contract_id,
        ContractStatus.PROCESSING,
    )

    _save_version(
        version,
        ProcessingStatus.EXTRACTING,
    )

    result = _extract(version)

    version.full_text = result.text
    version.page_count = result.page_count
    version.language = result.language

    # Persist the extracted text now, while the version document has no
    # risk-run fields yet -- the run ends with _patch_version_status (a
    # narrow patch that protects the risk pointer) and never writes
    # full_text back, so anything reading version["fullText"] from Cosmos
    # later (clause extraction, the text viewer, ask) would see nothing.
    _save_version(version, ProcessingStatus.EXTRACTING)

    save_pages(
        result.pages,
        version.id,
        version.organization_id,
    )

    job_tracking.start(
        job,
        JobStage.EMBEDDING,
    )

    _chunk_and_embed(
        version,
        result,
    )

    job_tracking.start(
        job,
        JobStage.DATES,
    )

    dates = extract_dates(
        version.organization_id,
        version.contract_id,
        version.id,
        result,
    )

    save_contract_dates(
        dates,
        version.organization_id,
    )

    job_tracking.start(job, JobStage.SUMMARY)
    _summarize(version, result)

    job_tracking.start(job, JobStage.CLASSIFICATION)
    _classify(version)

    job_tracking.start(job, JobStage.CLAUSES)
    _extract_clauses(version)

    chunks = get_chunks_for_version(
        version.organization_id,
        version.id,
    )

    _analyze_risks(version, chunks)

    _patch_version_status(
        version,
        ProcessingStatus.DONE,
    )

    set_contract_status(
        version.organization_id,
        version.contract_id,
        ContractStatus.READY,
    )

    job_tracking.succeed(job)


def _summarize(version: VersionDocument, result: ExtractionResult) -> None:
    """Generate and store the AI summary and extracted fields.

    Uses the pages already produced by extraction (not a re-fetch from
    storage) so this doesn't depend on save_pages having committed yet.
    Deliberately swallows its own failures (generate_and_save_summary
    already logs and returns None rather than raising) for the same reason
    _classify does: an enrichment step failing must never stop the contract
    from finishing processing and becoming ready.
    """
    pages = [
        {"pageNumber": page.page_number, "text": page_text(page)}
        for page in result.pages
    ]
    generate_and_save_summary(
        version.organization_id,
        version.contract_id,
        version.id,
        pages,
    )


def _extract_clauses(version: VersionDocument) -> None:
    """Extract and store the version's clauses.

    Runs after classification because the contract type it reads is set there.
    The version is passed as the item just written rather than read back, so the
    text extracted moments ago is what gets used.

    Swallows its own failures for the same reason _classify, _summarize and
    _analyze_risks do: an enrichment step must never stop a contract from
    finishing processing and becoming ready.
    """
    contract = get_contract_by_id(
        version.organization_id,
        version.contract_id,
    )
    if contract is None:
        logger.warning(
            "no contract for version %s, skipping clause extraction",
            version.id,
        )
        return

    try:
        extract_and_save_clauses(
            version.organization_id,
            version.to_item(),
            contract,
        )
    except Exception:
        logger.exception(
            "could not extract clauses for version %s",
            version.id,
        )


def _classify(version: VersionDocument) -> None:
    """Detect and store the contract's type.

    Deliberately swallows its own failures (classify_and_save_contract_type
    already logs and returns None rather than raising) so that a
    classification hiccup never stops the contract from finishing
    processing and becoming ready -- it is an enrichment, not a
    requirement.
    """
    classify_and_save_contract_type(
        version.organization_id,
        version.contract_id,
        version.full_text or "",
    )


def _analyze_risks(
    version: VersionDocument,
    chunks: list[dict],
) -> None:
    """Run and store the risk analysis for this version.

    Deliberately swallows its own failures -- most often the model failing
    to quote evidence verbatim -- so that a risk-analysis hiccup never
    stops the contract from finishing processing and becoming ready. It is
    an enrichment, not a requirement, the same as _classify and _summarize.
    analyze_and_store_version_risks persists nothing until the run
    completes, so a caught failure leaves no partial findings behind.
    """
    try:
        analyze_and_store_version_risks(
            organization_id=version.organization_id,
            contract_id=version.contract_id,
            version_id=version.id,
            chunks=chunks,
        )
    except Exception:
        logger.exception(
            "risk analysis failed for version %s; "
            "contract will finish processing without risk findings",
            version.id,
        )


def _chunk_and_embed(
    version: VersionDocument,
    result: ExtractionResult,
) -> None:
    """Split, embed, and save the extracted text."""

    chunks = chunk_text(
        result,
        version.id,
    )
    embeddings = embed_texts([chunk.text for chunk in chunks])

    save_chunks(
        chunks,
        version.organization_id,
        embeddings=embeddings,
    )


def _extract(
    version: VersionDocument,
) -> ExtractionResult:
    with get_storage().open(version.file_path) as file:
        return extract_text(file)


def _save_version(
    version: VersionDocument,
    status: ProcessingStatus,
) -> None:
    """Save extracted version fields before analysis starts."""

    version.processing_status = status

    get_contracts_container().upsert_item(version.to_item())


def _patch_version_status(
    version: VersionDocument,
    status: ProcessingStatus,
) -> None:
    """Update status without overwriting the committed risk run."""

    version.processing_status = status

    get_contracts_container().patch_item(
        item=version.id,
        partition_key=version.organization_id,
        patch_operations=[
            {
                "op": "set",
                "path": "/processingStatus",
                "value": status.value,
            }
        ],
    )


def message_for(
    exc: Exception,
) -> str:
    for error_type, message in USER_FACING_ERRORS.items():
        if isinstance(exc, error_type):
            return message

    return UNEXPECTED_MESSAGE
