import { get, getBlob, post } from "@/lib/api-client";
import type {
  ApprovalReview,
  ApprovalReviewApiResponse,
  ApprovalIssueApiResponse,
  ApprovalIssue,
  ApprovalDecisionRecordApiResponse,
  ApprovalDecisionRecord,
  ApprovalDecisionType,
} from "@/types/contract";

function mapIssue(data: ApprovalIssueApiResponse): ApprovalIssue {
  return {
    findingId: data.finding_id,
    category: data.category,
    severity: data.severity,
    pageNumber: data.page_number,
    evidence: data.evidence,
    findingType: data.finding_type,
  };
}

function mapDecisionRecord(data: ApprovalDecisionRecordApiResponse): ApprovalDecisionRecord {
  return {
    decision: data.decision,
    reason: data.reason,
    decidedBy: data.decided_by,
    decidedAt: data.decided_at,
  };
}

function mapApprovalReview(data: ApprovalReviewApiResponse): ApprovalReview {
  return {
    recommendation: data.recommendation,
    explanation: data.explanation,
    healthScore: data.health_score,
    readiness: {
      percent: data.readiness.percent,
      checklist: data.readiness.checklist,
    },
    blockingIssues: data.blocking_issues.map(mapIssue),
    attentionIssues: data.attention_issues.map(mapIssue),
    history: data.history.map(mapDecisionRecord),
    processingTimeline: data.processing_timeline,
  };
}

// GET: the real, current approval review for a contract - recommendation,
// readiness, blocking/attention issues, and full decision history.
export async function getApprovalReview(contractId: string, visitorId?: string): Promise<ApprovalReview> {
  const data = await get<ApprovalReviewApiResponse>(
    `/api/contracts/${contractId}/approval-review`,
    visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}
  );
  return mapApprovalReview(data);
}

// POST: records a real, permanent approval decision. Every decision
// requires a written reason - there is no quick "approve" with no context.
export async function submitApprovalDecision(
  contractId: string,
  decision: ApprovalDecisionType,
  reason: string
): Promise<ApprovalDecisionRecord> {
  const data = await post<ApprovalDecisionRecordApiResponse>(
    `/api/contracts/${contractId}/approval-review/decision`,
    { decision, reason }
  );
  return mapDecisionRecord(data);
}

// GET: a real PDF export of the current approval review - the same data
// shown on the page, in a downloadable document a manager can share.
export async function downloadApprovalPackage(contractId: string): Promise<void> {
  const { blob, filename } = await getBlob(`/api/contracts/${contractId}/approval-review/package`);
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename ?? "approval-package.pdf";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
}
