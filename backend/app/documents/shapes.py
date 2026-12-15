from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.documents.enums import (
    AnswerMode,
    ApprovalDecisionType,
    BusinessImpact,
    CategorizationStatus,
    CitationTargetType,
    ClauseCategory,
    ContractDateType,
    ContractStatus,
    ContractType,
    ContractTypeSource,
    DecisionType,
    DocumentType,
    FindingStatus,
    FindingType,
    JobStage,
    JobStatus,
    ProcessingStatus,
    SenderType,
    Severity,
    SummaryFieldKey,
    UserRole,
)

CONTRACTS_CONTAINER = "contracts"
CHUNKS_CONTAINER = "chunks"
PARTITION_KEY_PATH = "/organizationId"

# all-MiniLM-L6-v2, agreed with Zaina and Nagham
EMBEDDING_DIM = 384


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Document(BaseModel):
    """What every document carries. organizationId is the partition key."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )

    id: str
    type: DocumentType
    organization_id: str

    def to_item(self) -> dict[str, Any]:
        """The dict to hand to Cosmos. camelCase, JSON-safe."""

        return self.model_dump(
            mode="json",
            by_alias=True,
        )


class OrganizationDocument(Document):
    type: DocumentType = DocumentType.ORGANIZATION

    name: str
    created_at: datetime = Field(default_factory=utc_now)


class UserDocument(Document):
    type: DocumentType = DocumentType.USER

    external_id: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool = True
    created_at: datetime = Field(default_factory=utc_now)


class ContractDocument(Document):
    type: DocumentType = DocumentType.CONTRACT

    name: str
    status: ContractStatus = ContractStatus.UPLOADED
    created_by: str
    created_at: datetime = Field(default_factory=utc_now)
    # set by the classification pass during processing; null until that has
    # run (or if it failed -- classification failure must never block a
    # contract from becoming ready)
    contract_type: ContractType | None = None
    # who last set contract_type -- lets the UI show "AI-detected" vs
    # "Manually corrected" and lets a manual correction stick
    contract_type_source: ContractTypeSource | None = None


class ContractDateDocument(Document):
    type: DocumentType = DocumentType.CONTRACT_DATE

    contract_id: str
    version_id: str
    date_type: ContractDateType
    found: bool
    value: str | None = None
    date: datetime | None = None
    derived: bool = False
    needs_review: bool = False
    page_number: int | None = None
    created_at: datetime = Field(default_factory=utc_now)


class VersionDocument(Document):
    type: DocumentType = DocumentType.VERSION

    contract_id: str
    version_number: int = 1
    file_name: str
    file_path: str
    file_url: str | None = None
    file_type: str | None = None
    file_size_bytes: int | None = None
    file_hash: str | None = None
    page_count: int | None = None
    language: str = "en"
    processing_status: ProcessingStatus = ProcessingStatus.PENDING

    # Extraction writes this, and contract readers use it.
    full_text: str | None = None

    # Clause extraction commits a run only after every
    # clause belonging to that run has been stored.
    clause_extraction_completed_at: datetime | None = None
    current_clause_run_id: str | None = None
    # whether the committed run's categorization step produced a usable result
    # (US 200). None on a version whose run predates this field -- treated as
    # SUCCESS. FAILED means missing-clause detection was skipped for the run.
    categorization_status: CategorizationStatus | None = None

    # Risk analysis follows the same run-based model.
    # A run becomes visible only after every finding has
    # been stored and current_risk_run_id is patched.
    risk_analysis_completed_at: datetime | None = None
    current_risk_run_id: str | None = None

    uploaded_by: str
    uploaded_at: datetime = Field(default_factory=utc_now)


class JobDocument(Document):
    type: DocumentType = DocumentType.JOB

    version_id: str
    stage: JobStage = JobStage.UPLOAD
    status: JobStatus = JobStatus.PENDING
    attempt: int = 1
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class ChunkDocument(Document):
    type: DocumentType = DocumentType.CHUNK

    version_id: str
    chunk_order: int
    text: str
    page_number: int | None = None
    bounding_boxes: list[dict[str, float]] = Field(default_factory=list)
    char_start: int | None = None
    char_end: int | None = None
    language: str | None = None
    heading_path: str | None = None
    token_count: int | None = None
    embedding: list[float] | None = None
    created_at: datetime = Field(default_factory=utc_now)


class PageDocument(Document):
    type: DocumentType = DocumentType.PAGE

    version_id: str
    page_number: int
    text: str
    created_at: datetime = Field(default_factory=utc_now)


class ClauseDocument(Document):
    type: DocumentType = DocumentType.CLAUSE

    version_id: str

    # The extraction run this clause belongs to.
    # Runs write disjoint ID namespaces.
    run_id: str
    clause_order: int

    # The model's own label is retained unchanged.
    raw_type: str
    category: ClauseCategory | None = None
    text: str
    # 1-based page this clause starts on in the source PDF (US 201 / Task
    # 1842). Resolved after extraction by matching the clause text against
    # the stored page texts; None when no confident match was found and on
    # clauses extracted before this field existed. Additive on purpose --
    # a later story can add bounding boxes alongside it for in-page
    # highlighting without touching extraction.
    page_number: int | None = None
    created_at: datetime = Field(default_factory=utc_now)


class MissingClauseFindingDocument(Document):
    """An expected clause category that no extracted clause covered (US 203).

    Derived from the canonical ``category`` only, never ``raw_type``. One
    document per missing category, written under the same ``run_id`` as the
    clause run it came from and swept when that run is superseded. ``status``
    stays OPEN until an Editor accepts / rejects / overrides it (Story 204).
    """

    type: DocumentType = DocumentType.MISSING_CLAUSE_FINDING
    contract_id: str
    version_id: str
    run_id: str
    finding_type: FindingType = FindingType.MISSING_CLAUSE
    category: ClauseCategory
    # the contract type whose expected-clause profile flagged this gap
    contract_type: ContractType
    explanation: str
    status: FindingStatus = FindingStatus.OPEN
    created_at: datetime = Field(default_factory=utc_now)


class MissingClauseDecision(BaseModel):
    """An immutable audit entry for one Editor decision on a missing-clause
    finding (Story 204). Mirrors ``FindingDecision`` (risk findings), plus the
    fields missing-clause review needs specifically:

    - ``override_value`` / ``justification`` -- override captures BOTH the
      Editor's own clause text and their reasoning, not one combined field.
    - ``run_id`` / ``contract_type`` -- the context this decision was made
      against. Compared on read to the finding's CURRENT context to detect a
      decision that no longer applies (re-run, or a contract-type correction)
      and needs re-review, rather than being silently kept or dropped.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )

    decision: DecisionType
    decided_by: str
    decided_at: datetime = Field(default_factory=utc_now)
    override_value: str | None = None
    justification: str | None = None
    run_id: str
    contract_type: ContractType


class MissingClauseDecisionDocument(Document):
    """The human decision on one missing-clause category (Story 204).

    Kept as its own document, independent of ``MissingClauseFindingDocument``,
    because findings are run-scoped and swept on the next extraction run
    (``delete_superseded_clause_runs``) -- a decision stored ON the finding
    would lose its history the moment the run that produced it is superseded.
    This document's id is stable across runs (``{version_id}-missing-
    {category}``, built by the missing-clause-decisions service) so a
    decision survives re-extraction.

    ``status``/``override_value``/``justification`` reflect only the LATEST
    decision; ``decisions`` is the full append-only history. ``decided_run_id``
    / ``decided_contract_type`` are the context of that latest decision --
    whether it still applies to the current committed run and contract type
    (and therefore whether ``needs_re_review`` should show) is derived at read
    time, never stored, so it can never drift out of sync with live data.
    """

    type: DocumentType = DocumentType.MISSING_CLAUSE_DECISION
    contract_id: str
    version_id: str
    category: ClauseCategory
    status: FindingStatus
    override_value: str | None = None
    justification: str | None = None
    decided_run_id: str
    decided_contract_type: ContractType
    decisions: list[MissingClauseDecision] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class ConversationDocument(Document):
    type: DocumentType = DocumentType.CONVERSATION

    # None on a thread asked across every contract rather than about one
    contract_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Citation(BaseModel):
    """Where a fact in an answer came from. Nested inside a message."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )

    target_type: CitationTargetType
    target_id: str
    page_number: int | None = None


class MessageDocument(Document):
    type: DocumentType = DocumentType.MESSAGE

    conversation_id: str
    sender_type: SenderType

    # Position in the thread.
    sequence: int
    text: str
    citations: list[Citation] = Field(default_factory=list)
    # only on an answer, and absent on any stored before answers had a mode
    answer_mode: AnswerMode | None = None
    created_at: datetime = Field(default_factory=utc_now)


class FindingDecision(BaseModel):
    """An immutable audit entry for a user's finding decision."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )

    decision: DecisionType
    decided_by: str
    decided_at: datetime = Field(default_factory=utc_now)
    replacement_wording: str | None = None


class RiskFindingDocument(Document):
    """One immutable finding belonging to one analysis run."""

    type: DocumentType = DocumentType.RISK_FINDING

    contract_id: str
    version_id: str
    run_id: str
    finding_order: int
    finding_type: FindingType
    severity: Severity
    business_impact: BusinessImpact
    category: str
    evidence: str | None = None
    chunk_id: str | None = None
    page_number: int | None = None
    protection_id: str | None = None
    explanation: str
    suggested_wording: str | None = None
    status: FindingStatus = FindingStatus.OPEN
    replacement_wording: str | None = None
    decisions: list[FindingDecision] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class SummaryFieldValue(BaseModel):
    key: SummaryFieldKey
    # None means the AI could not find this field in the contract -- shown
    # as a "missing" indicator on the detail page, never a blank/error
    value: str | None = None
    # which page the value came from, so the field can jump to its source.
    # None whenever value is None, and may still be None even with a value
    # if the model didn't report a page for it. Kept as-is across an edit --
    # even after a correction it still points roughly at where the AI found
    # the original value, which is still useful context
    page_number: int | None = None
    # who set the CURRENT value and when. Left as None for a field the AI
    # produced that has never been corrected; set on every manual edit.
    # The full history of every edit (not just the latest) is in
    # SummaryFieldEditDocument -- this is just a convenient read of "last
    # touched by/when" so the summary response doesn't need a second call
    edited_by: str | None = None
    edited_at: datetime | None = None


class SummaryDocument(Document):
    type: DocumentType = DocumentType.SUMMARY
    version_id: str
    contract_id: str
    summary_text: str
    fields: list[SummaryFieldValue]
    generated_at: datetime = Field(default_factory=utc_now)


class SummaryFieldEditDocument(Document):
    """One append-only row per edit to a summary field -- the audit log
    that makes corrections traceable. SummaryFieldValue.edited_by/edited_at
    only ever show the LATEST edit; this is the full history, oldest first
    when queried in insertion order."""
    type: DocumentType = DocumentType.SUMMARY_FIELD_EDIT
    version_id: str
    contract_id: str
    field_key: SummaryFieldKey
    previous_value: str | None
    new_value: str | None
    edited_by: str
    edited_at: datetime = Field(default_factory=utc_now)


class ContractDeletionAuditDocument(Document):
    type: DocumentType = DocumentType.CONTRACT_DELETION_AUDIT

    contract_id: str
    deleted_by: str
    deleted_at: datetime = Field(default_factory=utc_now)


class ApprovalDecisionDocument(Document):
    """One append-only row per approval decision - the real, auditable
    history of every human decision made on a contract's approval
    review. Never edited or deleted, only ever appended to."""

    type: DocumentType = DocumentType.APPROVAL_DECISION
    contract_id: str
    version_id: str
    decision: ApprovalDecisionType
    reason: str
    decided_by: str
    decided_at: datetime = Field(default_factory=utc_now)
