export type ContractStatus = "uploaded" | "processing" | "ready" | "archived";
export type VersionProcessingStatus = "pending" | "extracting" | "done" | "failed";
export type JobStage = "upload" | "extraction" | "embedding" | "dates" | "summary" | "classification" | "clauses";
export type JobStatus = "pending" | "running" | "succeeded" | "failed" | "retrying";
export type RiskSeverity = "high" | "medium" | "low";

export type RiskBusinessImpact = "financial" | "operational" | "compliance";

export type ApprovalRecommendation = "ready" | "conditional" | "not_ready";
export type ApprovalDecisionType = "approve" | "request_changes" | "reject";

export interface ApprovalChecklistItemApiResponse {
  label: string;
  complete: boolean;
}
export interface ApprovalReadinessApiResponse {
  percent: number;
  checklist: ApprovalChecklistItemApiResponse[];
}
export interface ApprovalIssueApiResponse {
  finding_id: string;
  category: string;
  severity: RiskSeverity;
  page_number: number | null;
  evidence: string | null;
  finding_type: RiskFindingType;
}
export interface ApprovalDecisionRecordApiResponse {
  decision: ApprovalDecisionType;
  reason: string;
  decided_by: string;
  decided_at: string;
}
export interface ApprovalTimelineEventApiResponse {
  label: string;
  timestamp: string;
}
export interface ApprovalReviewApiResponse {
  recommendation: ApprovalRecommendation | null;
  explanation: string | null;
  health_score: number | null;
  readiness: ApprovalReadinessApiResponse;
  blocking_issues: ApprovalIssueApiResponse[];
  attention_issues: ApprovalIssueApiResponse[];
  history: ApprovalDecisionRecordApiResponse[];
  processing_timeline: ApprovalTimelineEventApiResponse[];
}

export interface ApprovalChecklistItem {
  label: string;
  complete: boolean;
}
export interface ApprovalReadiness {
  percent: number;
  checklist: ApprovalChecklistItem[];
}
export interface ApprovalIssue {
  findingId: string;
  category: string;
  severity: RiskSeverity;
  pageNumber: number | null;
  evidence: string | null;
  findingType: RiskFindingType;
}
export interface ApprovalDecisionRecord {
  decision: ApprovalDecisionType;
  reason: string;
  decidedBy: string;
  decidedAt: string;
}

export interface ApprovalTimelineEvent {
  label: string;
  timestamp: string;
}
export interface ApprovalReview {
  recommendation: ApprovalRecommendation | null;
  explanation: string | null;
  healthScore: number | null;
  readiness: ApprovalReadiness;
  blockingIssues: ApprovalIssue[];
  attentionIssues: ApprovalIssue[];
  history: ApprovalDecisionRecord[];
  processingTimeline: ApprovalTimelineEvent[];
}

export type RiskFindingStatus = "open" | "accepted" | "rejected" | "overridden";
export type ContractType =
  | "nda"
  | "employment"
  | "lease"
  | "vendor"
  | "service_agreement"
  | "framework_agreement"
  | "partnership"
  | "licensing"
  | "other";
export type ContractTypeSource = "ai" | "manual";
// Every value ContractType can take, in the fixed order the correction
// dropdown should list them. Keep this in sync with ContractType in
// backend/app/documents/enums.py -- there is no endpoint for the full set
// on purpose, the same way ContractStatus/RiskSeverity are mirrored here
// rather than fetched.
export const CONTRACT_TYPE_OPTIONS: { value: ContractType; label: string }[] = [
  { value: "nda", label: "NDA" },
  { value: "employment", label: "Employment" },
  { value: "lease", label: "Lease" },
  { value: "vendor", label: "Vendor" },
  { value: "service_agreement", label: "Service Agreement" },
  { value: "framework_agreement", label: "Framework Agreement" },
  { value: "partnership", label: "Partnership" },
  { value: "licensing", label: "Licensing" },
  { value: "other", label: "Other" },
];
export function contractTypeLabel(type: ContractType | null): string {
  if (type === null) return "Unclassified";
  return CONTRACT_TYPE_OPTIONS.find((option) => option.value === type)?.label ?? type;
}
export type RiskDecisionType = "accept" | "reject" | "override" | "revert";
export type RiskFindingType =
  | "risky_language"
  | "missing_clause"
  | "missing_protection"
  | "unfair_language";

export interface ContractListItem {
  id: string;
  name: string;
  status: ContractStatus;
  page_count: number | null;
  uploaded_at: string | null;
  error_message: string | null;
  contract_type: ContractType | null;
  // which version the row is showing, and how many the contract has
  version_number: number | null;
  version_count: number;
}

export interface ContractListResponse {
  items: ContractListItem[];
  page: number;
  page_size: number;
  total_items: number;
}

export interface ContractVersionApiResponse {
  version_number: number;
  uploaded_by: string;
  uploaded_at: string;
  file_name: string;
  file_url: string | null;
  file_size_bytes: number | null;
  page_count: number | null;
  processing_status: VersionProcessingStatus;
  error_message: string | null;
}

export interface ContractVersionSummaryApiResponse {
  version_id: string;
  version_number: number;
  file_name: string;
  uploaded_at: string;
  processing_status: VersionProcessingStatus;
}

export interface ContractApiResponse {
  id: string;
  name: string;
  status: ContractStatus;
  contract_type: ContractType | null;
  contract_type_source: ContractTypeSource | null;
  current_version: ContractVersionApiResponse;
  versions: ContractVersionSummaryApiResponse[];
}

export interface ContractTypeApiResponse {
  id: string;
  contract_type: ContractType;
  contract_type_source: ContractTypeSource;
}

export type SummaryFieldKey = "parties" | "effective_date" | "termination_date" | "governing_law";

// Keep in sync with backend/app/documents/enums.py's SummaryFieldKey and the
// order the field cards should render in.
export const SUMMARY_FIELD_ORDER: SummaryFieldKey[] = [
  "parties",
  "effective_date",
  "termination_date",
  "governing_law",
];

export const SUMMARY_FIELD_LABELS: Record<SummaryFieldKey, string> = {
  parties: "Parties",
  effective_date: "Effective Date",
  termination_date: "Termination Date",
  governing_law: "Governing Law",
};

export interface SummaryFieldApiResponse {
  key: SummaryFieldKey;
  value: string | null;
  page_number: number | null;
  edited_by: string | null;
  edited_at: string | null;
}

export interface SummaryApiResponse {
  contract_id: string;
  version_number: number;
  summary_text: string;
  fields: SummaryFieldApiResponse[];
  generated_at: string;
}

export interface SummaryField {
  key: SummaryFieldKey;
  value: string | null;
  pageNumber: number | null;
  editedBy: string | null;
  editedAt: string | null;
}

export interface ContractSummary {
  summaryText: string;
  fields: SummaryField[];
  generatedAt: string;
}

export interface FieldEditLogEntryApiResponse {
  previous_value: string | null;
  new_value: string | null;
  edited_by: string;
  edited_at: string;
}

export interface FieldEditHistoryApiResponse {
  field_key: SummaryFieldKey;
  edits: FieldEditLogEntryApiResponse[];
}

export interface FieldEditLogEntry {
  previousValue: string | null;
  newValue: string | null;
  editedBy: string;
  editedAt: string;
}

export interface ContractJobApiResponse {
  job_id: string;
  version_id: string;
  stage: JobStage;
  status: JobStatus;
  error_message: string | null;
  last_changed_at: string;
}

export interface Contract {
  id: string;
  name: string;
  status: ContractStatus;
  contractType: ContractType | null;
  contractTypeSource: ContractTypeSource | null;
  processingStatus: VersionProcessingStatus;
  uploadedBy: string;
  uploadDate: string;
  fileName: string;
  fileUrl: string | null;
  fileSizeBytes: number | null;
  pageCount: number | null;
  versionNumber: number;
  errorMessage: string | null;
  // newest first, including the current one
  versions: ContractVersionSummary[];
}

export interface ContractVersionSummary {
  versionId: string;
  versionNumber: number;
  fileName: string;
  uploadedAt: string;
  processingStatus: VersionProcessingStatus;
}

export interface ContractJobStatus {
  stage: JobStage;
  status: JobStatus;
  errorMessage: string | null;
}

export interface ContractTextChunkApiResponse {
  page_number: number | null;
  chunk_order: number;
  text: string;
}

export interface ContractTextApiResponse {
  contract_id: string;
  version_number: number;
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
  items: ContractTextChunkApiResponse[];
}

export interface TextChunk {
  pageNumber: number | null;
  text: string;
}

export interface ContractTextPage {
  page: number;
  totalPages: number;
  chunks: TextChunk[];
}

export interface FilterValuesResponse {
  statuses: string[];
  contract_types: string[];
}

export interface RiskFindingDecisionApiResponse {
  decision: RiskDecisionType;
  decided_by: string;
  decided_at: string;
  replacement_wording: string | null;
}

export interface RiskFindingApiResponse {
  id: string;
  finding_type: RiskFindingType;
  severity: RiskSeverity;
  business_impact: RiskBusinessImpact;
  category: string;
  evidence: string | null;
  page_number: number | null;
  explanation: string;
  suggested_wording: string | null;
  status: RiskFindingStatus;
  replacement_wording: string | null;
  decisions: RiskFindingDecisionApiResponse[];
  created_at: string;
}

export interface RiskFindingListApiResponse {
  findings: RiskFindingApiResponse[];
}

export interface RiskFindingDecision {
  decision: RiskDecisionType;
  decidedBy: string;
  decidedAt: string;
  replacementWording: string | null;
}
export interface RiskFinding {
  id: string;
  findingType: RiskFindingType;
  severity: RiskSeverity;
  businessImpact: RiskBusinessImpact;
  category: string;
  evidence: string | null;
  pageNumber: number | null;
  explanation: string;
  suggestedWording: string | null;
  status: RiskFindingStatus;
  replacementWording: string | null;
  decisions: RiskFindingDecision[];
}

// A single decision, flattened out of whichever finding it belongs to, so
// every decision across the whole contract can be shown in one combined list.
export interface RiskAuditEntry {
  findingId: string;
  findingCategory: string;
  decision: RiskDecisionType;
  decidedBy: string;
  decidedAt: string;
}
export interface ClauseApiResponse {
  raw_type: string;
  // Canonical clause category; null if unavailable.
  category: string | null;
  text: string;
  // 1-based page this clause starts on in the source PDF. null when the
  // clause could not be located, and on clauses extracted before page
  // linking existed.
  page_number: number | null;
}

export interface ClauseListApiResponse {
  contract_id: string;
  version_number: number;
  extraction_ran: boolean;
  clauses: ClauseApiResponse[];
}

export interface Clause {
  rawType: string;
  category: string | null;
  text: string;
  // 1-based source page in the original PDF, or null when it isn't known
  pageNumber: number | null;
}

// shown for clauses whose category is null
export const UNCATEGORIZED_LABEL = "Uncategorized";

export interface ClauseExtractionResult {
  clauses: Clause[];
  extractionRan: boolean;
}

// --- Missing-clause findings (Story 203) -----------------------------------
// ContractType / ContractTypeSource / CONTRACT_TYPE_OPTIONS / contractTypeLabel
// are defined once at the top of this file (Task 1737's taxonomy).

// the persisted finding status; OPEN until an Editor decides it (Story 204)
export type FindingStatus = "open" | "accepted" | "rejected" | "overridden";

// what an Editor can do to a missing-clause finding (Story 204)
export type DecisionType = "accept" | "reject" | "override";

// expected-clause profiles built from a single fixture; surfaced as a note only
export const PROVISIONAL_CONTRACT_TYPES: ReadonlySet<ContractType> =
  new Set<ContractType>(["service_agreement", "framework_agreement", "lease"]);

// --- Human review of missing-clause findings (Story 204) -------------------

export interface MissingClauseDecisionEntryApiResponse {
  decision: DecisionType;
  decided_by: string;
  decided_at: string;
  override_value: string | null;
  justification: string | null;
}

export interface MissingClauseDecisionEntry {
  decision: DecisionType;
  decidedBy: string;
  decidedAt: string;
  overrideValue: string | null;
  justification: string | null;
}

export interface MissingClauseFindingApiResponse {
  id: string;
  category: string;
  explanation: string;
  expected_because: ContractType;
  status: FindingStatus;
  // whether this category is still among the CURRENT run's findings -- False
  // only once it's been resolved for good (a category that's genuinely no
  // longer missing never becomes "missing" again for that same decision, so
  // this never reverts to True the way a contract-type re-review can clear)
  still_missing: boolean;
  override_value: string | null;
  justification: string | null;
  // both null until an Editor has ever decided this category
  decided_by: string | null;
  decided_at: string | null;
  // true when a decision exists but no longer applies -- see still_missing
  // and re_review_reason for why. Always false when nothing has been decided.
  needs_re_review: boolean;
  re_review_reason: string | null;
  // the FULL decision history, not just the latest -- so "a history of
  // decisions is retained" is something the Editor can actually see
  decisions: MissingClauseDecisionEntryApiResponse[];
}

// not_run   -> no clause-extraction run has committed for this version
// ok        -> a run committed and categorization succeeded (findings may be empty)
// categorization_unavailable -> a run committed but categorization failed, so the
//              expected-vs-present check was skipped; findings is always empty
export type MissingClauseAnalysisState =
  | "not_run"
  | "ok"
  | "categorization_unavailable";

export interface MissingClauseApiResponse {
  contract_id: string;
  version_number: number;
  analysis_state: MissingClauseAnalysisState;
  contract_type: ContractType | null;
  findings: MissingClauseFindingApiResponse[];
}

export interface MissingClauseFinding {
  id: string;
  category: string;
  explanation: string;
  expectedBecause: ContractType;
  status: FindingStatus;
  stillMissing: boolean;
  overrideValue: string | null;
  justification: string | null;
  decidedBy: string | null;
  decidedAt: string | null;
  needsReReview: boolean;
  reReviewReason: string | null;
  decisions: MissingClauseDecisionEntry[];
}

export interface MissingClauseResult {
  analysisState: MissingClauseAnalysisState;
  contractType: ContractType | null;
  findings: MissingClauseFinding[];
}

export type ClauseChange = "unchanged" | "changed" | "added" | "removed";

export interface ComparedContractApiResponse {
  contract_id: string;
  name: string;
  version_number: number;
}

export type SegmentChange = "same" | "added" | "removed";

export interface TextSegmentApiResponse {
  text: string;
  change: SegmentChange;
}

export interface TextSegment {
  text: string;
  change: SegmentChange;
}

export interface ComparedClauseApiResponse {
  label: string;
  change: ClauseChange;
  left_text: string | null;
  right_text: string | null;
  similarity: number;
  left_segments: TextSegmentApiResponse[];
  right_segments: TextSegmentApiResponse[];
}

export interface ContractComparisonApiResponse {
  left: ComparedContractApiResponse;
  right: ComparedContractApiResponse;
  summary: Record<ClauseChange, number>;
  change_summary: string | null;
  clauses: ComparedClauseApiResponse[];
}

export interface ComparedContract {
  contractId: string;
  name: string;
  versionNumber: number;
}

export interface ComparedClause {
  label: string;
  change: ClauseChange;
  leftText: string | null;
  rightText: string | null;
  similarity: number;
  // the wording split up, so the changed parts can be marked
  leftSegments: TextSegment[];
  rightSegments: TextSegment[];
}

export interface ContractComparison {
  left: ComparedContract;
  right: ComparedContract;
  summary: Record<ClauseChange, number>;
  // written by the model. null when nothing differs, and when it could not be reached
  changeSummary: string | null;
  clauses: ComparedClause[];
}


export interface DocumentUrlApiResponse {
  url: string;
  expires_at: string;
}

export interface DocumentUrl {
  url: string;
  expiresAt: string;
}

export interface ContractIntelligenceSummaryApiResponse {
  contract_id: string;
  health_score: number | null;
  risk_level: RiskSeverity | null;
  expiry_date: string | null;
  expiry_days: number | null;
}

export interface ContractIntelligenceSummary {
  contractId: string;
  healthScore: number | null;
  riskLevel: RiskSeverity | null;
  expiryDate: string | null;
  expiryDays: number | null;
}