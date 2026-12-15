import { get, patch } from "@/lib/api-client";
import type {
  RiskFinding,
  RiskFindingApiResponse,
  RiskFindingListApiResponse,
  RiskFindingDecision,
  RiskDecisionType,
  RiskAuditEntry,
} from "@/types/contract";

function mapDecision(data: RiskFindingApiResponse["decisions"][number]): RiskFindingDecision {
  return {
    decision: data.decision,
    decidedBy: data.decided_by,
    decidedAt: data.decided_at,
    replacementWording: data.replacement_wording,
  };
}


function mapRiskFinding(data: RiskFindingApiResponse): RiskFinding {
  return {
    id: data.id,
    findingType: data.finding_type,
    severity: data.severity,
    businessImpact: data.business_impact,
    category: data.category,
    evidence: data.evidence,
    pageNumber: data.page_number,
    explanation: data.explanation,
    suggestedWording: data.suggested_wording,
    status: data.status,
    replacementWording: data.replacement_wording,
    decisions: data.decisions.map(mapDecision),
  };
}


// GET: returns every finding stored for the contract's current risk-analysis
// run. Never runs the analysis itself - that happens as part of processing.
export async function getRiskFindings(contractId: string, visitorId?: string): Promise<RiskFinding[]> {
  const data = await get<RiskFindingListApiResponse>(
    `/api/contracts/${contractId}/risks`,
    visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}
  );
  return data.findings.map(mapRiskFinding);
}

// PATCH: records a real decision (accept/reject/override) against one
// finding. There is no "revert to open" - decisions are one-way, matching
// the real backend.
export async function updateRiskFindingStatus(
  contractId: string,
  findingId: string,
  decision: RiskDecisionType,
  replacementWording: string | null = null
): Promise<RiskFinding> {
  const data = await patch<RiskFindingApiResponse>(
    `/api/contracts/${contractId}/risks/${findingId}/decision`,
    {
      decision,
      replacement_wording: replacementWording,
    }
  );
  return mapRiskFinding(data);
}

// There's no separate audit-log endpoint - each finding carries its own
// decisions array. This flattens every finding's decisions into one
// combined list, newest first, for the audit trail view.
export async function getRiskAuditLog(contractId: string, visitorId?: string): Promise<RiskAuditEntry[]> {
  const findings = await getRiskFindings(contractId, visitorId);

  const entries: RiskAuditEntry[] = findings.flatMap((finding) =>
    finding.decisions.map((decision) => ({
      findingId: finding.id,
      findingCategory: finding.category,
      decision: decision.decision,
      decidedBy: decision.decidedBy,
      decidedAt: decision.decidedAt,
    }))
  );

  return entries.sort((a, b) => new Date(b.decidedAt).getTime() - new Date(a.decidedAt).getTime());
}