from types import SimpleNamespace

import pytest

from app.documents.enums import (
    ContractStatus,
    JobStage,
    JobStatus,
    ProcessingStatus,
)
from app.documents.shapes import (
    JobDocument,
    VersionDocument,
)
from app.services import job_tracking, processing
from app.services.processing import (
    CORRUPT_PDF_MESSAGE,
    ENCRYPTED_PDF_MESSAGE,
    MISSING_FILE_MESSAGE,
    SCANNED_PDF_MESSAGE,
    UNEXPECTED_MESSAGE,
    message_for,
)
from app.services.text_extraction import (
    CorruptPdfError,
    EncryptedPdfError,
    NoTextLayerError,
)
from app.storage import ObjectNotFoundError

ORG = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def job():
    return JobDocument(
        id="job-1",
        organization_id=ORG,
        version_id="version-1",
    )


@pytest.fixture(autouse=True)
def no_external_services(monkeypatch):
    """Keep unit tests independent from Cosmos and AI."""

    monkeypatch.setattr(
        job_tracking,
        "_save",
        lambda job: None,
    )
    monkeypatch.setattr(
        processing,
        "get_contract_by_id",
        lambda organization_id, contract_id: {"id": contract_id},
    )
    monkeypatch.setattr(
        processing,
        "extract_and_save_clauses",
        lambda organization_id, version, contract: [],
    )
    monkeypatch.setattr(
        processing,
        "get_chunks_for_version",
        lambda organization_id, version_id: [],
    )
    monkeypatch.setattr(
        processing,
        "analyze_and_store_version_risks",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        processing,
        "_patch_version_status",
        lambda version, status: setattr(
            version,
            "processing_status",
            status,
        ),
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            NoTextLayerError("page 1 has no text"),
            SCANNED_PDF_MESSAGE,
        ),
        (
            EncryptedPdfError("password"),
            ENCRYPTED_PDF_MESSAGE,
        ),
        (
            CorruptPdfError("broken xref"),
            CORRUPT_PDF_MESSAGE,
        ),
        (
            ObjectNotFoundError("org/contract/version/file.pdf"),
            MISSING_FILE_MESSAGE,
        ),
    ],
)
def test_known_failures_get_a_readable_message(
    error,
    expected,
):
    assert message_for(error) == expected


def test_a_scanned_pdf_says_so_plainly(job):
    job_tracking.fail(
        job,
        message_for(NoTextLayerError("no text")),
    )

    assert job.status is JobStatus.FAILED
    assert "scanned PDF" in job.error_message
    assert "NoTextLayerError" not in job.error_message


def test_unknown_failures_do_not_leak_internals():
    message = message_for(ZeroDivisionError("division by zero at line 41"))

    assert message == UNEXPECTED_MESSAGE
    assert "division" not in message


def test_storage_key_is_never_exposed_to_the_user():
    key = "org-1/contract-2/version-3/Very Private Agreement.pdf"

    assert key not in message_for(ObjectNotFoundError(key))


def test_every_extraction_error_is_covered():
    from app.services import text_extraction

    subclasses = {
        cls
        for cls in vars(text_extraction).values()
        if isinstance(cls, type)
        and issubclass(
            cls,
            text_extraction.ExtractionError,
        )
        and cls is not text_extraction.ExtractionError
    }

    assert subclasses <= set(processing.USER_FACING_ERRORS)


def test_start_marks_the_job_running_and_stamps_the_time(
    job,
):
    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )

    assert job.status is JobStatus.RUNNING
    assert job.stage is JobStage.EXTRACTION
    assert job.started_at is not None
    assert job.finished_at is None


def test_a_retry_keeps_the_original_start_time(job):
    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )
    first_started = job.started_at

    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )

    assert job.started_at == first_started


def test_start_clears_the_error_from_a_previous_attempt(
    job,
):
    job.error_message = SCANNED_PDF_MESSAGE

    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )

    assert job.error_message is None


def test_succeed_records_the_finish_time(job):
    job_tracking.succeed(job)

    assert job.status is JobStatus.SUCCEEDED
    assert job.finished_at is not None
    assert job.error_message is None


def test_a_failed_job_is_never_left_looking_unfinished(
    job,
):
    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )
    job_tracking.fail(
        job,
        CORRUPT_PDF_MESSAGE,
    )

    assert job.status not in {
        JobStatus.PENDING,
        JobStatus.RUNNING,
    }
    assert job.finished_at is not None
    assert job.error_message == CORRUPT_PDF_MESSAGE


def test_the_job_document_survives_a_round_trip(
    job,
):
    job_tracking.start(
        job,
        JobStage.EXTRACTION,
    )

    item = job.to_item()
    restored = JobDocument.model_validate(item)

    assert item["status"] == "running"
    assert item["organizationId"] == ORG
    assert restored.started_at == job.started_at


def test_the_statuses_the_pipeline_uses_exist():
    assert ProcessingStatus.EXTRACTING
    assert ProcessingStatus.DONE
    assert ProcessingStatus.FAILED


def test_successful_processing_updates_contract_status(
    job,
    monkeypatch,
):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )

    contract_statuses = []
    fixed_chunks = [
        {
            "id": "chunk-1",
            "versionId": version.id,
            "text": "Contract text",
        }
    ]
    analysis_calls = []
    patched_statuses = []

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=1,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(
        processing,
        "_chunk_and_embed",
        lambda current_version, result: None,
    )
    monkeypatch.setattr(
        processing,
        "_classify",
        lambda current_version: None,
    )
    monkeypatch.setattr(
        processing,
        "save_pages",
        lambda pages, version_id, organization_id: None,
    )
    monkeypatch.setattr(
        processing,
        "_save_version",
        lambda current_version, status: None,
    )
    monkeypatch.setattr(
        processing,
        "_patch_version_status",
        lambda current_version, status: patched_statuses.append(status),
    )
    monkeypatch.setattr(
        processing,
        "set_contract_status",
        lambda organization_id, contract_id, status: contract_statuses.append(
            (
                organization_id,
                contract_id,
                status,
            )
        ),
    )
    monkeypatch.setattr(
        processing,
        "extract_dates",
        lambda organization_id, contract_id, version_id, result: [],
    )
    monkeypatch.setattr(
        processing,
        "save_contract_dates",
        lambda dates, organization_id: None,
    )
    monkeypatch.setattr(
        processing,
        "get_chunks_for_version",
        lambda organization_id, version_id: fixed_chunks,
    )
    monkeypatch.setattr(
        processing,
        "analyze_and_store_version_risks",
        lambda **kwargs: analysis_calls.append(kwargs),
    )

    processing._run(
        version,
        job,
    )

    assert analysis_calls == [
        {
            "organization_id": ORG,
            "contract_id": "contract-1",
            "version_id": "version-1",
            "chunks": fixed_chunks,
        }
    ]
    assert patched_statuses == [ProcessingStatus.DONE]
    assert contract_statuses == [
        (
            ORG,
            "contract-1",
            ContractStatus.PROCESSING,
        ),
        (
            ORG,
            "contract-1",
            ContractStatus.READY,
        ),
    ]


def test_processing_persists_the_extracted_text_on_the_version(job, monkeypatch):
    # The run ends with _patch_version_status (status only), so full_text
    # must be saved during the run or it never reaches Cosmos and clause
    # extraction / the text viewer read an empty document.
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )
    saved_texts = []

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=3,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: None)
    monkeypatch.setattr(processing, "_classify", lambda v: None)
    monkeypatch.setattr(processing, "_extract_clauses", lambda v: None)
    monkeypatch.setattr(processing, "_summarize", lambda v, r: None)
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(
        processing,
        "_save_version",
        lambda current_version, status: saved_texts.append(current_version.full_text),
    )
    monkeypatch.setattr(processing, "set_contract_status", lambda org, cid, status: None)
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    processing._run(version, job)

    assert "Extracted contract text" in saved_texts
    assert version.page_count == 3


def a_version(**overrides):
    fields = {
        "id": "version-1",
        "organization_id": ORG,
        "contract_id": "contract-1",
        "file_name": "agreement.pdf",
        "file_path": "contracts/agreement.pdf",
        "uploaded_by": "demo-editor",
    }
    fields.update(overrides)
    return VersionDocument(**fields)


def test_clauses_are_extracted_from_the_text_just_written(monkeypatch):
    # the version is passed as the item in hand, not read back, so the text
    # extracted moments earlier is what gets used
    seen = {}
    monkeypatch.setattr(processing, "get_contract_by_id", lambda org, cid: {"id": cid})
    monkeypatch.setattr(
        processing,
        "extract_and_save_clauses",
        lambda org, version, contract: seen.update(org=org, version=version, contract=contract),
    )

    processing._extract_clauses(a_version(full_text="Extracted contract text"))

    assert seen["org"] == ORG
    assert seen["version"]["fullText"] == "Extracted contract text"
    assert seen["contract"] == {"id": "contract-1"}


def test_a_clause_extraction_failure_does_not_stop_processing(monkeypatch):
    """extract_and_save_clauses can raise, and an enrichment step must never
    stop a contract from finishing processing and becoming ready."""

    def explode(org, version, contract):
        raise RuntimeError("the model would not answer")

    monkeypatch.setattr(processing, "get_contract_by_id", lambda org, cid: {"id": cid})
    monkeypatch.setattr(processing, "extract_and_save_clauses", explode)

    processing._extract_clauses(a_version())


def test_a_missing_contract_skips_clause_extraction(monkeypatch):
    monkeypatch.setattr(processing, "get_contract_by_id", lambda org, cid: None)
    monkeypatch.setattr(
        processing,
        "extract_and_save_clauses",
        lambda org, version, contract: pytest.fail("should not have run"),
    )

    processing._extract_clauses(a_version())


def test_the_job_records_the_clause_stage(job, monkeypatch):
    stages = []
    monkeypatch.setattr(job_tracking, "start", lambda current_job, stage: stages.append(stage))
    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=1,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: None)
    monkeypatch.setattr(processing, "_summarize", lambda v, r: None)
    monkeypatch.setattr(processing, "_classify", lambda v: None)
    monkeypatch.setattr(processing, "_extract_clauses", lambda v: None)
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(processing, "_save_version", lambda v, status: None)
    monkeypatch.setattr(processing, "_patch_version_status", lambda v, status: None)
    monkeypatch.setattr(processing, "set_contract_status", lambda org, cid, status: None)
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    processing._run(a_version(), job)

    assert JobStage.CLAUSES in stages


def test_a_classification_failure_does_not_stop_processing(job, monkeypatch):
    """classify_and_save_contract_type already swallows its own errors and
    returns None -- _classify must not add a new way for a classification
    problem to fail the whole run."""
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )
    contract_statuses = []

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=1,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: None)
    monkeypatch.setattr(
        processing,
        "classify_and_save_contract_type",
        lambda org, contract_id, full_text: None,
    )
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(processing, "_save_version", lambda v, status: None)
    monkeypatch.setattr(
        processing,
        "set_contract_status",
        lambda org, cid, status: contract_statuses.append(status),
    )
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    processing._run(version, job)

    assert contract_statuses[-1] == ContractStatus.READY
    assert job.status.value == "succeeded"


def test_processing_runs_summarization_and_classification_after_embedding(job, monkeypatch):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )
    events = []

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=1,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: events.append("embed"))
    monkeypatch.setattr(processing, "get_contract_by_id", lambda org, cid: {"id": cid})
    monkeypatch.setattr(
        processing,
        "extract_and_save_clauses",
        lambda org, version, contract: events.append("clauses") or [],
    )
    monkeypatch.setattr(
        processing,
        "generate_and_save_summary",
        lambda org, contract_id, version_id, pages: events.append("summarize") or None,
    )
    monkeypatch.setattr(
        processing,
        "classify_and_save_contract_type",
        lambda org, contract_id, full_text: events.append("classify") or None,
    )
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(processing, "_save_version", lambda v, status: None)
    monkeypatch.setattr(processing, "set_contract_status", lambda org, cid, status: None)
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    processing._run(version, job)

    # clauses come after classification, which is what sets the contract type
    # the extraction reads
    assert events == ["embed", "summarize", "classify", "clauses"]


def test_summarization_uses_the_pages_already_produced_by_extraction(job, monkeypatch):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )
    page = SimpleNamespace(page_number=1, blocks=[SimpleNamespace(text="hello")])

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="hello",
            page_count=1,
            language="en",
            pages=[page],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: None)
    monkeypatch.setattr(processing, "classify_and_save_contract_type", lambda org, cid, text: None)
    monkeypatch.setattr(processing, "_extract_clauses", lambda v: None)
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(processing, "_save_version", lambda v, status: None)
    monkeypatch.setattr(processing, "set_contract_status", lambda org, cid, status: None)
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    captured = {}

    def fake_generate(org, contract_id, version_id, pages):
        captured["pages"] = pages
        return None

    monkeypatch.setattr(processing, "generate_and_save_summary", fake_generate)

    processing._run(version, job)

    assert captured["pages"] == [{"pageNumber": 1, "text": "hello"}]


def test_a_summarization_failure_does_not_stop_processing(job, monkeypatch):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )
    contract_statuses = []

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=1,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: None)
    monkeypatch.setattr(
        processing,
        "generate_and_save_summary",
        lambda org, contract_id, version_id, pages: None,
    )
    monkeypatch.setattr(processing, "classify_and_save_contract_type", lambda org, cid, text: None)
    monkeypatch.setattr(processing, "_extract_clauses", lambda v: None)
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(processing, "_save_version", lambda v, status: None)
    monkeypatch.setattr(
        processing,
        "set_contract_status",
        lambda org, cid, status: contract_statuses.append(status),
    )
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    processing._run(version, job)

    assert contract_statuses[-1] == ContractStatus.READY
    assert job.status.value == "succeeded"


def test_a_risk_analysis_failure_does_not_stop_processing(job, monkeypatch):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="agreement.pdf",
        file_path="contracts/agreement.pdf",
        uploaded_by="demo-editor",
    )
    contract_statuses = []

    monkeypatch.setattr(
        processing,
        "_extract",
        lambda current_version: SimpleNamespace(
            text="Extracted contract text",
            page_count=1,
            language="en",
            pages=[],
        ),
    )
    monkeypatch.setattr(processing, "_chunk_and_embed", lambda v, r: None)
    monkeypatch.setattr(
        processing,
        "generate_and_save_summary",
        lambda org, contract_id, version_id, pages: None,
    )
    monkeypatch.setattr(processing, "classify_and_save_contract_type", lambda org, cid, text: None)
    monkeypatch.setattr(processing, "_extract_clauses", lambda v: None)
    monkeypatch.setattr(processing, "save_pages", lambda pages, version_id, organization_id: None)
    monkeypatch.setattr(processing, "_save_version", lambda v, status: None)
    monkeypatch.setattr(
        processing,
        "set_contract_status",
        lambda org, cid, status: contract_statuses.append(status),
    )
    monkeypatch.setattr(processing, "extract_dates", lambda org, cid, vid, result: [])
    monkeypatch.setattr(processing, "save_contract_dates", lambda dates, org: None)

    def boom(**kwargs):
        raise RuntimeError("the model did not quote evidence verbatim")

    monkeypatch.setattr(processing, "analyze_and_store_version_risks", boom)

    processing._run(version, job)

    assert contract_statuses[-1] == ContractStatus.READY
    assert job.status.value == "succeeded"
    assert version.processing_status == ProcessingStatus.DONE


def test_a_failed_run_does_not_leave_the_contract_on_processing(job, monkeypatch):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="scan.pdf",
        file_path="contracts/scan.pdf",
        uploaded_by="demo-editor",
    )

    contract_statuses = []

    monkeypatch.setattr(
        processing,
        "get_version",
        lambda organization_id, version_id: version,
    )
    monkeypatch.setattr(
        processing,
        "get_job_for_version",
        lambda organization_id, version_id: job,
    )
    monkeypatch.setattr(
        processing,
        "set_contract_status",
        lambda organization_id, contract_id, status: contract_statuses.append(status),
    )
    monkeypatch.setattr(
        processing,
        "_run",
        lambda current_version, current_job: (_ for _ in ()).throw(NoTextLayerError("no text layer")),
    )

    processing.process_version(
        ORG,
        "version-1",
    )

    assert contract_statuses == [ContractStatus.UPLOADED]
    assert ContractStatus.PROCESSING not in contract_statuses


def test_failed_run_marks_version_and_job_failed(
    job,
    monkeypatch,
):
    version = VersionDocument(
        id="version-1",
        organization_id=ORG,
        contract_id="contract-1",
        file_name="scan.pdf",
        file_path="contracts/scan.pdf",
        uploaded_by="demo-editor",
    )

    patched_statuses = []

    monkeypatch.setattr(
        processing,
        "get_version",
        lambda organization_id, version_id: version,
    )
    monkeypatch.setattr(
        processing,
        "get_job_for_version",
        lambda organization_id, version_id: job,
    )
    monkeypatch.setattr(
        processing,
        "_patch_version_status",
        lambda current_version, status: patched_statuses.append(status),
    )
    monkeypatch.setattr(
        processing,
        "set_contract_status",
        lambda organization_id, contract_id, status: None,
    )
    monkeypatch.setattr(
        processing,
        "_run",
        lambda current_version, current_job: (_ for _ in ()).throw(NoTextLayerError("no text layer")),
    )

    processing.process_version(
        ORG,
        "version-1",
    )

    assert patched_statuses == [ProcessingStatus.FAILED]
    assert job.status is JobStatus.FAILED
    assert "scanned PDF" in job.error_message
