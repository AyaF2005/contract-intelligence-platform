from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Any
from uuid import UUID

from azure.cosmos import exceptions
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.dependencies import TEMPLATE_CONTRACT_IDS, current_organization_id
from app.data_access.clauses import (
    get_clauses_for_run,
    get_missing_clause_findings_for_run,
)
from app.data_access.contracts import (
    get_contract_by_id,
    get_contract_names,
    get_contract_version_by_hash,
    get_contracts_page_with_versions,
    get_current_version_for_contract,
    get_current_version_job,
    get_dates_for_version,
    get_distinct_contract_types,
    get_distinct_statuses,
    get_job_for_version,
    get_jobs_by_version_ids,
    get_paginated_pages,
    get_user_by_id,
    get_version_by_hash,
    get_versions_for_contract,
    set_contract_type,
    update_contract_date,
)
from app.data_access.conversations import (
    delete_conversation,
    get_conversation,
    get_conversations_page,
    get_messages,
    get_opening_questions,
)
from app.data_access.missing_clause_decisions import get_decisions_for_version
from app.data_access.pages import get_pages_for_version
from app.data_access.summary import get_field_edit_history, get_summary_for_version
from app.documents.enums import (
    CategorizationStatus,
    ClauseCategory,
    ContractDateType,
    ContractType,
    ContractTypeSource,
    ProcessingStatus,
    SummaryFieldKey,
)
from app.documents.shapes import ConversationDocument
from app.schemas.ask import AskRequest, AskResponse
from app.schemas.clauses import ClauseExtractionResponse, ClauseResponse
from app.schemas.comparison import (
    ClauseAcrossContractsResponse,
    ClauseTypeComparisonResponse,
    ComparedClauseResponse,
    ComparedContract,
    ComparisonSummary,
    ContractComparisonResponse,
    TextSegmentResponse,
)
from app.schemas.contract_dates import ContractDateCorrection, ContractDateResponse
from app.schemas.contracts import (
    AppliedFilters,
    ContractDetailResponse,
    ContractListItem,
    ContractListResponse,
    ContractTextChunkResponse,
    ContractTextResponse,
    ContractTypeResponse,
    ContractTypeUpdateRequest,
    ContractVersionResponse,
    ContractVersionSummary,
    DocumentUrlResponse,
    FilterValuesResponse,
)
from app.schemas.conversations import (
    CitationResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationSummaryResponse,
    MessageResponse,
)
from app.schemas.deadlines import DeadlineItem, DeadlinesResponse
from app.schemas.jobs import UploadStatus
from app.schemas.missing_clauses import (
    MissingClauseAnalysisState,
    MissingClauseDecisionRequest,
    MissingClauseDecisionResponse,
    MissingClauseFindingResponse,
    MissingClauseResponse,
)
from app.schemas.summary import (
    FieldEditHistoryResponse,
    FieldEditLogEntry,
    SummaryFieldResponse,
    SummaryFieldUpdateRequest,
    SummaryResponse,
)
from app.schemas.upload import (
    DuplicateContract,
    SimilarContract,
    SimilarContractResponse,
    UploadAccepted,
    VersionCandidate,
    VersionCandidateResponse,
)
from app.services.ask import ContractNotReadyError, ConversationNotFoundError, ask_contract
from app.services.clause_extraction import extract_and_save_clauses
from app.services.comparison import (
    ClauseChange,
    ClausesNotExtractedError,
    ComparedClause,
    compare_clause_types,
    compare_versions,
    count_changes,
    summarise_changes,
)
from app.services.comparison_report import build_report, report_filename
from app.services.contract_deletion import (
    ContractNotFoundError,
    hard_delete_contract,
)
from app.services.deadlines import get_upcoming_deadlines
from app.services.missing_clause_decisions import apply_missing_clause_decision
from app.services.missing_clauses import merge_findings_with_decisions
from app.services.processing import process_version
from app.services.summary import (
    SummaryNotFoundError,
    edit_summary_field,
    generate_and_save_summary,
)
from app.services.upload import UploadRejected, inspect_upload, store_upload, store_version
from app.services.version_attach import (
    ContractMissingError,
    NothingToMoveError,
    SameContractError,
    attach_as_version,
)
from app.services.version_comparison import (
    NotEnoughVersionsError,
    SameVersionError,
    VersionNotFoundError,
    VersionNotReadyError,
    comparable_versions,
)
from app.services.version_detection import find_version_candidate
from app.services.version_similarity import find_similar_contract
from app.storage import get_storage
from app.storage.base import ObjectNotFoundError, StorageNotConfiguredError

router = APIRouter()


@router.get("/", response_model=ContractListResponse)
def list_contracts(
    organization_id: UUID = Depends(current_organization_id),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    name: str | None = None,
    status: str | None = None,
    sort_by: str = "uploaded_date",
    sort_order: str = "desc",
    contract_type: str | None = None,
    language: str | None = None,
    uploaded_by: str | None = None,
    uploaded_after: str | None = None,
    uploaded_before: str | None = None,
):
    def build_items(contracts, versions_by_contract, counts_by_contract, org_id_string):
        version_ids = [version["id"] for version in versions_by_contract.values()]
        jobs_by_version = get_jobs_by_version_ids(org_id_string, version_ids)

        built = []
        for contract in contracts:
            current_version = versions_by_contract.get(contract["id"])
            current_job = (
                jobs_by_version.get(current_version["id"])
                if current_version
                else None
            )

            built.append(
                ContractListItem(
                    id=contract["id"],
                    name=contract["name"],
                    status=contract["status"],
                    page_count=(
                        current_version["pageCount"]
                        if current_version
                        else None
                    ),
                    uploaded_at=(
                        current_version["uploadedAt"]
                        if current_version
                        else None
                    ),
                    error_message=(
                        current_job.get("errorMessage")
                        if current_job
                        else None
                    ),
                    contract_type=contract.get("contractType"),
                    version_number=(
                        current_version["versionNumber"]
                        if current_version
                        else None
                    ),
                    version_count=counts_by_contract.get(contract["id"], 1),
                )
            )
        return built

    organization_id_string = str(organization_id)
    offset = (page - 1) * page_size
    contracts, versions_by_contract, counts_by_contract, total_items = (
        get_contracts_page_with_versions(
            organization_id_string,
            offset,
            page_size,
            name,
            status,
            sort_by,
            sort_order,
            contract_type,
            language,
            uploaded_by,
            uploaded_after,
            uploaded_before,
        )
    )

    items = build_items(contracts, versions_by_contract, counts_by_contract, organization_id_string)

    # The public template contracts always appear first on an unfiltered
    # page 1, whatever the visitor's own organization holds - a first-time
    # visitor always has something real to explore.
    is_default_view = page == 1 and not any(
        [name, status, contract_type, language, uploaded_by, uploaded_after, uploaded_before]
    )
    if is_default_view:
        template_org_string = str(settings.DEVELOPMENT_ORGANIZATION_ID)
        # Fetches a generous page (not just len(TEMPLATE_CONTRACT_IDS)) so the
        # 2 known template contracts are never crowded out of a "most recent
        # N" window by other contracts that may exist in this shared
        # organization - the filter below still narrows to just the real
        # template ids regardless of how many results come back here.
        template_contracts, template_versions, template_counts, _ = get_contracts_page_with_versions(
            template_org_string,
            0,
            100,
            None, None, "uploaded_date", "desc", None, None, None, None, None,
        )
        template_contracts = [c for c in template_contracts if c["id"] in TEMPLATE_CONTRACT_IDS]
        template_items = build_items(template_contracts, template_versions, template_counts, template_org_string)
        items = template_items + items
        total_items += len(template_items)

    return ContractListResponse(
        items=items,
        page=page,
        page_size=page_size,
        total_items=total_items,
        applied_filters=AppliedFilters(
            name=name,
            status=status,
            contract_type=contract_type,
            language=language,
            uploaded_by=uploaded_by,
            uploaded_after=uploaded_after,
            uploaded_before=uploaded_before,
            sort_by=sort_by,
            sort_order=sort_order,
        ),
    )


@router.post(
    "/",
    response_model=UploadAccepted,
    status_code=status.HTTP_201_CREATED,
)
def upload_contract(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(get_current_user),
):
    try:
        file_hash, size = inspect_upload(file)
    except UploadRejected as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from None

    organization_id = user["organizationId"]
    existing = get_version_by_hash(organization_id, file_hash)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_duplicate_of(existing),
        )

    try:
        contract, version, job = store_upload(
            user,
            file,
            file_hash,
            size,
        )
    except UploadRejected as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from None
    except exceptions.CosmosBatchOperationError:
        existing = get_version_by_hash(organization_id, file_hash)
        if existing is None:
            raise

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_duplicate_of(existing),
        ) from None

    background.add_task(
        process_version,
        organization_id,
        version.id,
    )

    return UploadAccepted(
        contract_id=contract.id,
        version_id=version.id,
        version_number=version.version_number,
        job_id=job.id,
        status=contract.status.value,
        file_name=version.file_name,
        file_size_bytes=version.file_size_bytes,
        file_url=version.file_url,
    )


@router.post(
    "/{contract_id}/versions",
    response_model=UploadAccepted,
    status_code=status.HTTP_201_CREATED,
)
def upload_contract_version(
    contract_id: str,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(get_current_user),
):
    """Adds an uploaded file to an existing contract as its next version."""
    organization_id = user["organizationId"]
    contract = get_contract_by_id(organization_id, contract_id)
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    try:
        file_hash, size = inspect_upload(file)
    except UploadRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None

    existing = get_contract_version_by_hash(organization_id, contract_id, file_hash)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=DuplicateContract(
                message="This file is already a version of this contract",
                contract_id=contract_id,
                version_id=existing["id"],
            ).model_dump(mode="json"),
        )

    try:
        version, job = store_version(user, contract, file, file_hash, size)
    except UploadRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from None

    background.add_task(process_version, organization_id, version.id)

    return UploadAccepted(
        contract_id=contract_id,
        version_id=version.id,
        version_number=version.version_number,
        job_id=job.id,
        status=contract["status"],
        file_name=version.file_name,
        file_size_bytes=version.file_size_bytes,
        file_url=version.file_url,
    )


@router.get(
    "/{contract_id}/status",
    response_model=UploadStatus,
)
def contract_status(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    organization = str(organization_id)

    if get_contract_by_id(organization, str(contract_id)) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    job = get_current_version_job(
        organization,
        str(contract_id),
    )
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This contract has no processing job yet",
        )

    return UploadStatus(
        job_id=job["id"],
        version_id=job["versionId"],
        stage=job["stage"],
        status=job["status"],
        error_message=job.get("errorMessage"),
        last_changed_at=datetime.fromtimestamp(
            job["_ts"],
            tz=timezone.utc,
        ),
    )


def _duplicate_of(version: dict[str, Any]) -> dict[str, Any]:
    return DuplicateContract(
        message="This file has already been uploaded",
        contract_id=version["contractId"],
        version_id=version["id"],
    ).model_dump(mode="json")


@router.post(
    "/{contract_id}/ask",
    response_model=AskResponse,
)
def ask(
    contract_id: str,
    payload: AskRequest,
    organization_id: UUID = Depends(current_organization_id),
):
    contract = get_contract_by_id(
        str(organization_id),
        contract_id,
    )
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    try:
        return ask_contract(
            str(organization_id),
            contract_id,
            payload.question,
            payload.conversation_id,
        )
    except ContractNotReadyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This contract has not finished processing yet.",
        ) from None
    except ConversationNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        ) from None


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationResponse,
)
def get_conversation_thread(
    conversation_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    """One thread, whichever contract it belongs to, or none."""
    organization = str(organization_id)
    conversation = get_conversation(organization, conversation_id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return _thread_response(organization, conversation)


@router.get(
    "/{contract_id}/conversations/{conversation_id}",
    response_model=ConversationResponse,
)
def get_contract_conversation(
    contract_id: str,
    conversation_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    organization = str(organization_id)
    if get_contract_by_id(organization, contract_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    conversation = get_conversation(organization, conversation_id)
    if conversation is None or conversation.contract_id != contract_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return _thread_response(organization, conversation)


def _thread_response(
    organization_id: str, conversation: ConversationDocument
) -> ConversationResponse:
    """One thread with everything said in it, in order."""
    return ConversationResponse(
        id=conversation.id,
        contract_id=conversation.contract_id,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[
            MessageResponse(
                id=message.id,
                sender_type=message.sender_type,
                text=message.text,
                citations=[
                    CitationResponse(
                        target_type=citation.target_type,
                        target_id=citation.target_id,
                        page_number=citation.page_number,
                    )
                    for citation in message.citations
                ],
                answer_mode=message.answer_mode,
                created_at=message.created_at,
            )
            for message in get_messages(organization_id, conversation.id)
        ],
    )


@router.post(
    "/{contract_id}/clauses",
    response_model=ClauseExtractionResponse,
)
def extract_contract_clauses(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    organization_id_string = str(organization_id)
    contract, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    if current_version.get("processingStatus") != ProcessingStatus.DONE.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This contract has not finished processing yet.",
        )

    try:
        clauses = extract_and_save_clauses(
            organization_id_string,
            current_version,
            contract,
        )
    except RuntimeError as exc:
        # the model call or its response parsing failed -- an upstream problem,
        # not the caller's (get_completion and the service both raise RuntimeError)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Clause extraction failed: {exc}",
        ) from exc

    return ClauseExtractionResponse(
        contract_id=contract_id,
        version_number=current_version["versionNumber"],
        extraction_ran=True,
        clauses=[
            ClauseResponse(
                raw_type=clause.raw_type,
                category=clause.category,
                text=clause.text,
                page_number=clause.page_number,
            )
            for clause in clauses
        ],
    )


def _to_summary_response(
    organization_id: str,
    contract_id: UUID,
    version_number: int,
    summary: dict[str, Any],
) -> SummaryResponse:
    return SummaryResponse(
        contract_id=contract_id,
        version_number=version_number,
        summary_text=summary["summaryText"],
        fields=[
            SummaryFieldResponse(
                key=field["key"],
                value=field.get("value"),
                page_number=field.get("pageNumber"),
                edited_by=_resolve_editor_name(organization_id, field.get("editedBy")),
                edited_at=field.get("editedAt"),
            )
            for field in summary["fields"]
        ],
        generated_at=summary["generatedAt"],
    )


def _resolve_editor_name(organization_id: str, user_id: str | None) -> str | None:
    """A field's editedBy is stored as a user id (same convention as
    Version.uploadedBy) -- resolve it to a display name for the response,
    falling back to the raw id if the user can't be found."""
    if user_id is None:
        return None
    user = get_user_by_id(organization_id, user_id)
    return user["fullName"] if user is not None else user_id


@router.get(
    "/{contract_id}/summary",
    response_model=SummaryResponse,
)
def get_contract_summary(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
    # a superseded version can still be read, it just cannot be edited
    version: str | None = Query(None),
):
    """Fetch the currently stored summary and extracted fields. 404 when
    none has been generated yet -- the caller can't distinguish "the
    contract is still processing" from "generation failed" from this alone,
    that's what /status is for."""
    organization_id_string = str(organization_id)
    _, current_version = _get_contract_and_version(
        organization_id_string,
        str(contract_id),
        version,
    )

    summary = get_summary_for_version(
        organization_id_string,
        current_version["id"],
    )
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No summary has been generated for this contract yet.",
        )

    return _to_summary_response(
        organization_id_string,
        contract_id,
        current_version["versionNumber"],
        summary,
    )


@router.post(
    "/{contract_id}/summary",
    response_model=SummaryResponse,
)
def create_contract_summary(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    """(Re)generate the summary and extracted fields for the current
    version. Generation already runs automatically once as part of
    processing (see services/processing.py) -- this exists for a manual
    retry after that pass failed, or to deliberately regenerate."""
    organization_id_string = str(organization_id)
    _, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    if current_version.get("processingStatus") != ProcessingStatus.DONE.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This contract has not finished processing yet.",
        )

    pages = get_pages_for_version(organization_id_string, current_version["id"])

    summary_document = generate_and_save_summary(
        organization_id_string,
        str(contract_id),
        current_version["id"],
        pages,
    )
    if summary_document is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Summary generation failed. Please try again.",
        )

    return _to_summary_response(
        organization_id_string,
        contract_id,
        current_version["versionNumber"],
        summary_document.to_item(),
    )


@router.patch(
    "/{contract_id}/summary/fields/{field_key}",
    response_model=SummaryFieldResponse,
)
def update_summary_field(
    contract_id: UUID,
    field_key: SummaryFieldKey,
    payload: SummaryFieldUpdateRequest,
    organization_id: UUID = Depends(current_organization_id),
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Manually correct one extracted field's value. A blank value clears
    the field back to "missing" rather than being rejected. Every call is
    logged to the field's edit history (see GET .../history), even if the
    value doesn't actually change -- the correction itself is the
    traceable action, not just its effect."""
    organization_id_string = str(organization_id)
    _, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    try:
        document = edit_summary_field(
            organization_id_string,
            str(contract_id),
            current_version["id"],
            field_key,
            payload.value,
            current_user["id"],
        )
    except SummaryNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No summary has been generated for this contract yet.",
        ) from None

    field = next(f for f in document.fields if f.key == field_key)
    return SummaryFieldResponse(
        key=field.key,
        value=field.value,
        page_number=field.page_number,
        edited_by=_resolve_editor_name(organization_id_string, field.edited_by),
        edited_at=field.edited_at,
    )


@router.get(
    "/{contract_id}/summary/fields/{field_key}/history",
    response_model=FieldEditHistoryResponse,
)
def get_summary_field_history(
    contract_id: UUID,
    field_key: SummaryFieldKey,
    organization_id: UUID = Depends(current_organization_id),
):
    """The full edit audit trail for one field, oldest first -- what makes
    a correction traceable beyond just seeing the field's current value."""
    organization_id_string = str(organization_id)
    _, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    edits = get_field_edit_history(
        organization_id_string,
        current_version["id"],
        field_key,
    )

    return FieldEditHistoryResponse(
        field_key=field_key,
        edits=[
            FieldEditLogEntry(
                previous_value=edit.get("previousValue"),
                new_value=edit.get("newValue"),
                edited_by=_resolve_editor_name(organization_id_string, edit["editedBy"])
                or edit["editedBy"],
                edited_at=edit["editedAt"],
            )
            for edit in edits
        ],
    )


@router.get(
    "/{contract_id}/clauses",
    response_model=ClauseExtractionResponse,
)
def list_contract_clauses(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
    # a superseded version can still be read, it just cannot be edited
    version: str | None = Query(None),
):
    """Return the clauses already stored for the current version.

    A pure read -- it never runs the model and never replaces stored
    clauses. Re-running extraction is the POST's job. Only the clauses of the
    version's committed run (``current_clause_run_id``) are returned, so a
    concurrent or half-written re-run is never observed. ``extraction_ran``
    is False until a run has completed for this version; once it has, it is
    True even if the run found zero clauses.
    """
    organization_id_string = str(organization_id)
    _, current_version = _get_contract_and_version(
        organization_id_string,
        str(contract_id),
        version,
    )

    run_id = current_version.get("currentClauseRunId")
    clauses = (
        get_clauses_for_run(organization_id_string, current_version["id"], run_id)
        if run_id
        else []
    )

    return ClauseExtractionResponse(
        contract_id=contract_id,
        version_number=current_version["versionNumber"],
        extraction_ran=current_version.get("clauseExtractionCompletedAt") is not None,
        clauses=[
            ClauseResponse(
                raw_type=clause["rawType"],
                category=clause.get("category"),
                text=clause["text"],
                page_number=clause.get("pageNumber"),
            )
            for clause in clauses
        ],
    )


def _missing_clause_analysis_state(version: dict) -> MissingClauseAnalysisState:
    """Which of the three missing-clause states the committed run is in.

    A missing ``categorizationStatus`` means the run predates that field and is
    treated as a success -- old runs keep the findings they already computed
    rather than being retroactively marked unavailable.
    """
    if version.get("clauseExtractionCompletedAt") is None:
        return MissingClauseAnalysisState.NOT_RUN
    if version.get("categorizationStatus") == CategorizationStatus.FAILED.value:
        return MissingClauseAnalysisState.CATEGORIZATION_UNAVAILABLE
    return MissingClauseAnalysisState.OK


@router.get(
    "/{contract_id}/missing-clauses",
    response_model=MissingClauseResponse,
    response_model_by_alias=False,
)
def list_contract_missing_clauses(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    """Return the missing-clause findings for the current version's committed
    run, merged with any decision an Editor has recorded (Story 204).

    A pure read -- it never runs clause extraction, categorisation, contract-type
    classification or missing-clause detection, and never calls the model. Only
    the findings of the version's committed run (``current_clause_run_id``) are
    read, so an in-progress or superseded run is never observed.

    ``analysis_state`` is ``not_run`` until a run has completed for this version;
    ``ok`` once one has (even if nothing was missing); and
    ``categorization_unavailable`` when the committed run's categorization
    failed, in which case missing-clause detection was skipped and ``findings``
    is empty -- not because nothing is missing.

    Decisions are only merged in when ``analysis_state`` is ``ok`` -- a
    decision from an earlier successful run cannot currently be verified
    against a run whose categorization failed, so it is left out here rather
    than mislabeled "no longer missing" (known follow-up, not Story 204 scope;
    it can never happen for ``not_run`` since a decision requires a completed
    run to exist at all).
    """
    organization_id_string = str(organization_id)
    contract, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    analysis_state = _missing_clause_analysis_state(current_version)

    run_id = current_version.get("currentClauseRunId")
    # a categorization-unavailable run never wrote findings; skip the read
    reads_findings = (
        run_id is not None
        and analysis_state is not MissingClauseAnalysisState.CATEGORIZATION_UNAVAILABLE
    )
    findings = (
        get_missing_clause_findings_for_run(
            organization_id_string, current_version["id"], run_id
        )
        if reads_findings
        else []
    )
    # decisions outlive the run that produced the finding they were made
    # against, so they are read whenever findings are (see docstring above)
    decisions = (
        get_decisions_for_version(organization_id_string, current_version["id"])
        if reads_findings
        else []
    )

    merged = merge_findings_with_decisions(
        findings,
        decisions,
        _contract_type_of(contract),
    )

    return MissingClauseResponse(
        contract_id=contract_id,
        version_number=current_version["versionNumber"],
        analysis_state=analysis_state,
        contract_type=contract.get("contractType"),
        findings=[MissingClauseFindingResponse(**item) for item in merged],
    )


def _contract_type_of(contract: dict) -> ContractType:
    """The contract's classified type, read from the contract document.

    Mirrors ``clause_extraction._contract_type_of`` (kept as a small local
    copy rather than a cross-module import, matching how ``classification.py``
    and ``clause_extraction.py`` each keep their own private conversion): a
    missing or unrecognised value resolves to ``OTHER`` rather than raising,
    since a decision endpoint must never 500 over a stale/blank contract type.
    """
    raw = contract.get("contractType")
    try:
        return ContractType(raw) if raw else ContractType.OTHER
    except ValueError:
        return ContractType.OTHER


@router.patch(
    "/{contract_id}/missing-clauses/{category}/decision",
    response_model=MissingClauseDecisionResponse,
    response_model_by_alias=False,
)
def decide_missing_clause(
    contract_id: UUID,
    category: ClauseCategory,
    payload: MissingClauseDecisionRequest,
    organization_id: UUID = Depends(current_organization_id),
    user: dict[str, Any] = Depends(get_current_user),
):
    """Record an Editor's Accept / Reject / Override decision on one
    missing-clause category (Story 204).

    The decision is stored independently of the run-scoped finding it was
    made against (``MissingClauseDecisionDocument`` is never swept on
    re-extraction, unlike ``MissingClauseFindingDocument``) -- it survives
    whatever the next clause-extraction run or contract-type correction does.
    The CURRENTLY committed run's ``run_id`` and the contract's CURRENT type
    are stamped onto the decision as the context it was made against; a later
    GET compares that context to what is current at read time to flag a
    decision that no longer applies, rather than silently keeping or
    dropping it.

    404s like every other contract-scoped route if the contract or its
    current version doesn't exist; 409s if no clause-extraction run has ever
    completed for this version, since there is then no run context to record
    the decision against.
    """
    organization_id_string = str(organization_id)
    contract, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    run_id = current_version.get("currentClauseRunId")
    if not run_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No clause-extraction run has completed for this version yet",
        )

    result = apply_missing_clause_decision(
        organization_id=organization_id_string,
        contract_id=str(contract_id),
        version_id=current_version["id"],
        run_id=run_id,
        contract_type=_contract_type_of(contract),
        category=category,
        user_id=user["id"],
        request=payload,
    )

    return MissingClauseDecisionResponse.model_validate(result)


# more than a handful of contracts stops being readable as one table, and each
# one is another set of clauses to line up
MAX_CONTRACTS_COMPARED = 5


@router.get(
    "/compare/clause-types",
    response_model=ClauseTypeComparisonResponse,
)
def compare_clause_types_across_contracts(
    contract_ids: list[str] = Query(..., alias="contract_id"),
    organization_id: UUID = Depends(current_organization_id),
):
    """What several contracts each say about every clause type, to show where they disagree."""
    organization_id_string = str(organization_id)

    if len(contract_ids) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pick at least two contracts to compare.",
        )
    if len(contract_ids) > MAX_CONTRACTS_COMPARED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Up to {MAX_CONTRACTS_COMPARED} contracts can be compared at once.",
        )
    if len(set(contract_ids)) != len(contract_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pick each contract only once.",
        )

    found = [_comparable_contract(organization_id_string, contract_id) for contract_id in contract_ids]

    try:
        rows = compare_clause_types(
            organization_id_string,
            [version for _, version in found],
        )
    except ClausesNotExtractedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Every contract needs its clauses extracted before they can be compared.",
        ) from None

    return ClauseTypeComparisonResponse(
        contracts=[_compared_contract(contract, version) for contract, version in found],
        clauses=[
            ClauseAcrossContractsResponse(
                label=row.label,
                present_in=row.present_in,
                consistent=row.consistent,
                texts=[clause.text if clause else None for clause in row.clauses],
            )
            for row in rows
        ],
    )


@router.get(
    "/{contract_id}/compare/{other_contract_id}",
    response_model=ContractComparisonResponse,
)
def compare_contracts(
    contract_id: str,
    other_contract_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    left, left_version, right, right_version, compared = _comparison(
        str(organization_id),
        contract_id,
        other_contract_id,
    )

    return _comparison_response(
        left,
        left_version,
        right,
        right_version,
        compared,
        summarise_changes(left["name"], right["name"], compared),
    )


def _comparison_response(
    left: dict[str, Any],
    left_version: dict[str, Any],
    right: dict[str, Any],
    right_version: dict[str, Any],
    compared: list[ComparedClause],
    change_summary: str | None,
) -> ContractComparisonResponse:
    counts = count_changes(compared)
    return ContractComparisonResponse(
        left=_compared_contract(left, left_version),
        right=_compared_contract(right, right_version),
        change_summary=change_summary,
        summary=ComparisonSummary(
            unchanged=counts[ClauseChange.UNCHANGED],
            changed=counts[ClauseChange.CHANGED],
            added=counts[ClauseChange.ADDED],
            removed=counts[ClauseChange.REMOVED],
        ),
        clauses=[
            ComparedClauseResponse(
                label=clause.label,
                change=clause.change,
                left_text=clause.left.text if clause.left else None,
                right_text=clause.right.text if clause.right else None,
                similarity=clause.similarity,
                left_segments=[
                    TextSegmentResponse(text=segment.text, change=segment.change)
                    for segment in clause.left_segments
                ],
                right_segments=[
                    TextSegmentResponse(text=segment.text, change=segment.change)
                    for segment in clause.right_segments
                ],
            )
            for clause in compared
        ],
    )


@router.get(
    "/{contract_id}/versions/compare",
    response_model=ContractComparisonResponse,
)
def compare_contract_versions(
    contract_id: str,
    left: str | None = None,
    right: str | None = None,
    organization_id: UUID = Depends(current_organization_id),
):
    """
    One contract against its own earlier self.

    With neither side given this is the previous version against the latest,
    which is what the page opens on.
    """
    organization_id_string = str(organization_id)
    contract = get_contract_by_id(organization_id_string, contract_id)
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    try:
        left_version, right_version = comparable_versions(
            organization_id_string, contract_id, left, right
        )
    except NotEnoughVersionsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{contract['name']} has only one version, so there is nothing to compare it with.",
        ) from None
    except SameVersionError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pick two different versions to compare.",
        ) from None
    except VersionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{contract['name']} has no version {exc.version_id}.",
        ) from None
    except VersionNotReadyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Version {exc.version_number} {exc.reason}, so it cannot be compared yet.",
        ) from None

    try:
        compared = compare_versions(organization_id_string, left_version, right_version)
    except ClausesNotExtractedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Both versions need their clauses extracted before they can be compared.",
        ) from None

    left_label = f"version {left_version['versionNumber']}"
    right_label = f"version {right_version['versionNumber']}"
    return _comparison_response(
        contract,
        left_version,
        contract,
        right_version,
        compared,
        summarise_changes(left_label, right_label, compared),
    )


@router.get(
    "/{contract_id}/compare/{other_contract_id}/report",
    response_class=Response,
)
def download_comparison_report(
    contract_id: str,
    other_contract_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    """The same comparison as a document to keep, rather than JSON to render."""
    left, _, right, _, compared = _comparison(
        str(organization_id),
        contract_id,
        other_contract_id,
    )

    report = build_report(
        left["name"],
        right["name"],
        compared,
        summarise_changes(left["name"], right["name"], compared),
    )
    filename = report_filename(left["name"], right["name"])
    return Response(
        content=report,
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _comparable_contract(
    organization_id: str, contract_id: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A contract and its current version, refused unless that version is processed."""
    contract, version = _get_contract_and_current_version(organization_id, contract_id)
    if version.get("processingStatus") != ProcessingStatus.DONE.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{contract['name']} has not finished processing yet.",
        )
    return contract, version


def _comparison(
    organization_id: str,
    contract_id: str,
    other_contract_id: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], list[ComparedClause]]:
    """Both contracts, their current versions and the clause comparison."""
    if contract_id == other_contract_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pick two different contracts to compare.",
        )

    left, left_version = _comparable_contract(organization_id, contract_id)
    right, right_version = _comparable_contract(organization_id, other_contract_id)

    try:
        compared = compare_versions(organization_id, left_version, right_version)
    except ClausesNotExtractedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Both contracts need their clauses extracted before they can be compared.",
        ) from None

    return left, left_version, right, right_version, compared


def _compared_contract(contract: dict[str, Any], version: dict[str, Any]) -> ComparedContract:
    return ComparedContract(
        contract_id=contract["id"],
        name=contract["name"],
        version_number=version["versionNumber"],
    )


@router.get(
    "/{contract_id}/similar",
    response_model=SimilarContractResponse,
)
def get_similar_contract(
    contract_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    """
    The contract this one reads like a later draft of, once it has been read.

    Catches what the checks before an upload cannot: a draft that was renamed
    and edited matches neither its old filename nor its old hash, but its
    clauses and its parties still give it away.
    """
    organization_id_string = str(organization_id)
    _, version = _get_contract_and_current_version(organization_id_string, contract_id)

    found = find_similar_contract(organization_id_string, contract_id, version)
    if found is None:
        return SimilarContractResponse()

    return SimilarContractResponse(
        similar=SimilarContract(
            contract_id=found.contract_id,
            name=found.name,
            next_version=found.next_version,
            reason=found.reason,
        )
    )


@router.post(
    "/{contract_id}/attach-to/{target_contract_id}",
    response_model=UploadAccepted,
    status_code=status.HTTP_201_CREATED,
)
def attach_contract_as_version(
    contract_id: str,
    target_contract_id: str,
    background: BackgroundTasks,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Move a contract into another as its next version, then delete it."""
    organization_id = user["organizationId"]

    try:
        moved, job = attach_as_version(
            organization_id, contract_id, target_contract_id, user
        )
    except SameContractError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A contract cannot be filed as a version of itself.",
        ) from None
    except ContractMissingError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Contract {exc.contract_id} not found",
        ) from None
    except NothingToMoveError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That contract has no stored file to move.",
        ) from None

    background.add_task(process_version, organization_id, moved.id)

    return UploadAccepted(
        contract_id=target_contract_id,
        version_id=moved.id,
        version_number=moved.version_number,
        job_id=job.id,
        status=ProcessingStatus.PENDING.value,
        file_name=moved.file_name,
        file_size_bytes=moved.file_size_bytes,
        file_url=moved.file_url,
    )


@router.get(
    "/version-candidate",
    response_model=VersionCandidateResponse,
)
def check_for_version_candidate(
    filename: str,
    file_hash: str = "",
    organization_id: UUID = Depends(current_organization_id),
):
    """
    Whether a file about to be uploaded looks like a new version of something held.

    Asked before the upload, so a yes can be routed straight to the versions
    endpoint and nothing is stored twice. Nothing is decided here -- the answer
    is put to the reader, who says which it is.
    """
    found = find_version_candidate(str(organization_id), filename, file_hash)
    if found is None:
        return VersionCandidateResponse()

    return VersionCandidateResponse(
        candidate=VersionCandidate(
            contract_id=found.contract_id,
            name=found.name,
            next_version=found.next_version,
            reason=found.reason,
            certain=found.certain,
        )
    )


@router.get(
    "/filter-values",
    response_model=FilterValuesResponse,
)
def get_filter_values(
    organization_id: UUID = Depends(current_organization_id),
):
    return FilterValuesResponse(
        statuses=get_distinct_statuses(str(organization_id)),
        contract_types=get_distinct_contract_types(
            str(organization_id)
        ),
    )


@router.post(
    "/ask",
    response_model=AskResponse,
)
def ask_across_contracts(
    payload: AskRequest,
    organization_id: UUID = Depends(current_organization_id),
):
    """Answers from every processed contract in the organization."""
    try:
        return ask_contract(
            str(organization_id),
            None,
            payload.question,
            payload.conversation_id,
        )
    except ContractNotReadyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No contract has finished processing yet.",
        ) from None
    except ConversationNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        ) from None


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
)
def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    organization_id: UUID = Depends(current_organization_id),
):
    """Every thread in the organization, most recently used first."""
    organization = str(organization_id)
    conversations, total_items = get_conversations_page(
        organization,
        (page - 1) * page_size,
        page_size,
    )

    titles = get_opening_questions(organization, [c.id for c in conversations])
    names = get_contract_names(organization, [c.contract_id for c in conversations])

    return ConversationListResponse(
        items=[
            ConversationSummaryResponse(
                id=conversation.id,
                contract_id=conversation.contract_id,
                contract_name=names.get(conversation.contract_id),
                title=titles.get(conversation.id),
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
            )
            for conversation in conversations
        ],
        page=page,
        page_size=page_size,
        total_items=total_items,
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_conversation(
    conversation_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    organization = str(organization_id)
    if get_conversation(organization, conversation_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    delete_conversation(organization, conversation_id)


@router.get(
    "/deadlines",
    response_model=DeadlinesResponse,
)
def get_deadlines(
    organization_id: UUID = Depends(current_organization_id),
):
    deadlines = get_upcoming_deadlines(str(organization_id))
    return DeadlinesResponse(
        items=[DeadlineItem(**item) for item in deadlines]
    )

def _get_contract_and_version(
    organization_id: str,
    contract_id: str,
    version_id: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    The version asked for, or the current one when none was named.

    Superseded versions stay readable: a contract's history is only worth
    keeping if it can be opened.
    """
    if version_id is None:
        return _get_contract_and_current_version(organization_id, contract_id)

    contract = get_contract_by_id(organization_id, contract_id)
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    for version in get_versions_for_contract(organization_id, contract_id):
        if version["id"] == version_id:
            return contract, version

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{contract['name']} has no version {version_id}.",
    )


def _get_contract_and_current_version(
    organization_id: str,
    contract_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    contract = get_contract_by_id(
        organization_id,
        contract_id,
    )
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    current_version = get_current_version_for_contract(
        organization_id,
        contract_id,
    )
    if current_version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Current contract version not found",
        )

    return contract, current_version


@router.get(
    "/{contract_id}",
    response_model=ContractDetailResponse,
)
def get_contract_detail(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
):
    organization_id_string = str(organization_id)
    contract, current_version = _get_contract_and_current_version(
        organization_id_string,
        str(contract_id),
    )

    uploader = get_user_by_id(
        organization_id_string,
        current_version["uploadedBy"],
    )
    uploaded_by = (
        uploader["fullName"]
        if uploader is not None
        else current_version["uploadedBy"]
    )

    job = get_job_for_version(
        organization_id_string,
        current_version["id"],
    )

    versions = get_versions_for_contract(organization_id_string, str(contract_id))

    return ContractDetailResponse(
        id=contract["id"],
        name=contract["name"],
        status=contract["status"],
        contract_type=contract.get("contractType"),
        contract_type_source=contract.get("contractTypeSource"),
        versions=[
            ContractVersionSummary(
                version_id=version["id"],
                version_number=version["versionNumber"],
                file_name=version["fileName"],
                uploaded_at=version["uploadedAt"],
                processing_status=version["processingStatus"],
            )
            for version in versions
        ],
        current_version=ContractVersionResponse(
            version_number=current_version["versionNumber"],
            uploaded_by=uploaded_by,
            uploaded_at=current_version["uploadedAt"],
            file_name=current_version["fileName"],
            file_url=current_version.get("fileUrl"),
            file_size_bytes=current_version.get("fileSizeBytes"),
            page_count=current_version.get("pageCount"),
            processing_status=current_version["processingStatus"],
            error_message=(
                job.error_message
                if job is not None
                else None
            ),
        ),
    )


@router.patch(
    "/{contract_id}/type",
    response_model=ContractTypeResponse,
)
def update_contract_type(
    contract_id: UUID,
    payload: ContractTypeUpdateRequest,
    organization_id: UUID = Depends(current_organization_id),
):
    """Let a user manually correct the (AI-detected or previously manually
    set) contract type. Always wins over whatever the classifier said --
    source is recorded as "manual" so the UI can show that this value was
    corrected by a person, not the model."""
    organization_id_string = str(organization_id)

    if get_contract_by_id(organization_id_string, str(contract_id)) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    set_contract_type(
        organization_id_string,
        str(contract_id),
        payload.contract_type,
        ContractTypeSource.MANUAL,
    )

    return ContractTypeResponse(
        id=contract_id,
        contract_type=payload.contract_type,
        contract_type_source=ContractTypeSource.MANUAL,
    )


@router.get(
    "/{contract_id}/text",
    response_model=ContractTextResponse,
)
def get_contract_text(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    # a superseded version can still be read, it just cannot be edited
    version: str | None = Query(None),
):
    organization_id_string = str(organization_id)
    _, current_version = _get_contract_and_version(
        organization_id_string,
        str(contract_id),
        version,
    )

    total_items, pages = get_paginated_pages(
        organization_id_string,
        current_version["id"],
        page,
        page_size,
    )

    return ContractTextResponse(
        contract_id=contract_id,
        version_number=current_version["versionNumber"],
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=(
            ceil(total_items / page_size)
            if total_items
            else 0
        ),
        items=[
            ContractTextChunkResponse(
                page_number=page_doc["pageNumber"],
                chunk_order=index,
                text=page_doc["text"],
            )
            for index, page_doc in enumerate(pages)
        ],
    )

DOCUMENT_URL_TTL_SECONDS = 600  # 10 minutes, per spec (10-15 min expiry)


@router.get(
    "/{contract_id}/document-url",
    response_model=DocumentUrlResponse,
)
def get_contract_document_url(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
    download: bool = Query(False),
    # a superseded version can still be read, it just cannot be edited
    version: str | None = Query(None),
):
    organization_id_string = str(organization_id)
    contract, current_version = _get_contract_and_version(
        organization_id_string,
        str(contract_id),
        version,
    )

    file_path = current_version.get("filePath")
    if not file_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original document not found",
        )
    download_filename = f"{contract['name']}.pdf" if download else None
    storage = get_storage()
    try:
        url = storage.url_for(
            file_path, 
            expires_in=DOCUMENT_URL_TTL_SECONDS,
            download_filename=download_filename
        )
        
    except ObjectNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original document not found",
        ) from None
    except StorageNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from None

    expires_at = datetime.now(timezone.utc) + timedelta(seconds=DOCUMENT_URL_TTL_SECONDS)

    return DocumentUrlResponse(url=url, expires_at=expires_at)

@router.get(
    "/{contract_id}/dates",
    response_model=list[ContractDateResponse],
)
def get_contract_dates(
    contract_id: str,
    organization_id: UUID = Depends(current_organization_id),
):
    _, version = _get_contract_and_current_version(
        str(organization_id),
        contract_id,
    )

    dates = get_dates_for_version(
        str(organization_id),
        version["id"],
    )

    return [
        ContractDateResponse(
            date_type=item.date_type,
            found=item.found,
            value=item.value,
            date=item.date,
            derived=item.derived,
            needs_review=item.needs_review,
            page_number=item.page_number,
        )
        for item in dates
    ]

@router.patch(
    "/{contract_id}/dates/{date_type}",
    response_model=ContractDateResponse,
)
def correct_contract_date(
    contract_id: str,
    date_type: ContractDateType,
    payload: ContractDateCorrection,
    organization_id: UUID = Depends(current_organization_id),
):
    contract = get_contract_by_id(str(organization_id), contract_id)
    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        )

    version = get_current_version_for_contract(str(organization_id), contract_id)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract has no version yet",
        )

    updated = update_contract_date(
        str(organization_id),
        version["id"],
        date_type.value,
        payload.value,
        payload.date,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Date not found for this contract",
        )

    return ContractDateResponse(
        date_type=updated.date_type,
        found=updated.found,
        value=updated.value,
        date=updated.date,
        derived=updated.derived,
        needs_review=updated.needs_review,
        page_number=updated.page_number,
    )


@router.delete(
    "/{contract_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_contract(
    contract_id: UUID,
    organization_id: UUID = Depends(current_organization_id),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> None:
    try:
        hard_delete_contract(
            organization_id=str(organization_id),
            contract_id=str(contract_id),
            deleted_by=current_user["id"],
        )
    except ContractNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contract not found",
        ) from None