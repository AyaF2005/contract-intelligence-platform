import enum


class DocumentType(str, enum.Enum):
    ORGANIZATION = "organization"
    USER = "user"
    CONTRACT = "contract"
    VERSION = "version"
    JOB = "job"
    CHUNK = "chunk"
    PAGE = "page"
    CONTRACT_DATE = "contract_date"
    CLAUSE = "clause"
    MISSING_CLAUSE_FINDING = "missing_clause_finding"
    MISSING_CLAUSE_DECISION = "missing_clause_decision"
    CONVERSATION = "conversation"
    MESSAGE = "message"
    RISK_FINDING = "risk_finding"
    SUMMARY = "summary"
    SUMMARY_FIELD_EDIT = "summary_field_edit"
    CONTRACT_DELETION_AUDIT = "contract_deletion_audit"
    APPROVAL_DECISION = "approval_decision"


class ApprovalDecisionType(str, enum.Enum):
    APPROVE = "approve"
    REQUEST_CHANGES = "request_changes"
    REJECT = "reject"


class UserRole(str, enum.Enum):
    EDITOR = "editor"
    APPROVER = "approver"


class ContractStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    ARCHIVED = "archived"


class ContractDateType(str, enum.Enum):
    START = "start"
    END = "end"
    RENEWAL = "renewal"
    NOTICE = "notice"


class ClauseCategory(str, enum.Enum):
    """The fixed canonical taxonomy a clause's raw_type is mapped to (US 200).

    raw_type stays exactly as the extraction model returned it; this is the
    separate, validated bucket used for grouping, filtering and -- later --
    clause comparison. OTHER is the deliberate fallback for anything that does
    not confidently fit one of the named categories.
    """

    TERMINATION = "Termination"
    CONFIDENTIALITY = "Confidentiality"
    INDEMNIFICATION = "Indemnification"
    GOVERNING_LAW = "Governing Law"
    LIABILITY = "Liability"
    PAYMENT_TERMS = "Payment Terms"
    DISPUTE_RESOLUTION = "Dispute Resolution"
    FORCE_MAJEURE = "Force Majeure"
    INTELLECTUAL_PROPERTY = "Intellectual Property"
    ASSIGNMENT = "Assignment"
    WARRANTY = "Warranty"
    COMPLIANCE = "Compliance"
    DATA_PROTECTION = "Data Protection"
    INSURANCE = "Insurance"
    AUDIT_RIGHTS = "Audit Rights"
    RENEWAL = "Renewal"
    NOTICES = "Notices"
    AMENDMENTS = "Amendments"
    EMPLOYMENT_TERMS = "Employment Terms"
    COMPENSATION = "Compensation"
    LEAVE = "Leave"
    OTHER = "Other"


class CategorizationStatus(str, enum.Enum):
    """Whether a clause-extraction run's categorization step produced a usable result (US 200).

    SUCCESS means every clause carries a validated assignment -- a named
    ``ClauseCategory`` or a deliberate ``OTHER``. FAILED means the batch could
    not be categorized (malformed model response, unusable shape, or incomplete
    index coverage after a retry); any ``OTHER`` values on those clauses are a
    fallback, not a signal, and downstream steps (US 203 missing-clause
    detection) must not treat them as "no such clause". ``None`` on a version
    predates this field and is treated as SUCCESS.
    """

    SUCCESS = "success"
    FAILED = "failed"


class ContractType(str, enum.Enum):
    NDA = "nda"
    EMPLOYMENT = "employment"
    LEASE = "lease"
    VENDOR = "vendor"
    SERVICE_AGREEMENT = "service_agreement"
    # added for US 203: G-Cloud is a framework agreement, not a plain service
    # agreement, and the missing-clause profile is built around that
    FRAMEWORK_AGREEMENT = "framework_agreement"
    PARTNERSHIP = "partnership"
    LICENSING = "licensing"
    OTHER = "other"


class ContractTypeSource(str, enum.Enum):
    AI = "ai"
    MANUAL = "manual"


class SummaryFieldKey(str, enum.Enum):
    """The fixed set of fields the summary pass extracts. Fixed (not
    free-form like clause raw_type) because the contract detail page renders
    one card per key and a field needs to be editable with a plain text
    input -- an open-ended set of fields would need a very different UI."""

    PARTIES = "parties"
    EFFECTIVE_DATE = "effective_date"
    TERMINATION_DATE = "termination_date"
    GOVERNING_LAW = "governing_law"


class ProcessingStatus(str, enum.Enum):
    PENDING = "pending"
    EXTRACTING = "extracting"
    DONE = "done"
    FAILED = "failed"


class ReviewStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CORRECTED = "corrected"
    REJECTED = "rejected"


class FindingType(str, enum.Enum):
    RISKY_LANGUAGE = "risky_language"
    MISSING_CLAUSE = "missing_clause"
    MISSING_PROTECTION = "missing_protection"
    UNFAIR_LANGUAGE = "unfair_language"


class Severity(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class BusinessImpact(str, enum.Enum):
    FINANCIAL = "financial"
    OPERATIONAL = "operational"
    COMPLIANCE = "compliance"

class FindingStatus(str, enum.Enum):
    OPEN = "open"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    OVERRIDDEN = "overridden"


class DecisionType(str, enum.Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    OVERRIDE = "override"
    REVERT = "revert"


class ReminderStatus(str, enum.Enum):
    SCHEDULED = "scheduled"
    SENT = "sent"
    FAILED = "failed"


class SenderType(str, enum.Enum):
    USER = "user"
    AI = "ai"


class AnswerMode(str, enum.Enum):
    """Where an answer's facts came from (Task 2190).

    ``grounded`` -- written from the retrieved passages, and cites them by number.
    ``general``  -- the passages did not answer the question, so the model answered
                    from general knowledge. It carries no citations and states
                    nothing as a term of this contract.
    ``counted``  -- the question was about the contracts as a set, so it was
                    answered from the dates, risks and clauses extracted from
                    every one of them rather than from any passage.
    """

    GROUNDED = "grounded"
    GENERAL = "general"
    COUNTED = "counted"


class CitationTargetType(str, enum.Enum):
    CHUNK = "chunk"
    CLAUSE = "clause"


class JobStage(str, enum.Enum):
    UPLOAD = "upload"
    EXTRACTION = "extraction"
    EMBEDDING = "embedding"
    DATES = "dates"
    SUMMARY = "summary"
    CLASSIFICATION = "classification"
    CLAUSES = "clauses"


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    RETRYING = "retrying"
