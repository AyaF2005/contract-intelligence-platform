import type {
  DecisionType,
  MissingClauseApiResponse,
  MissingClauseDecisionEntry,
  MissingClauseDecisionEntryApiResponse,
  MissingClauseFinding,
  MissingClauseFindingApiResponse,
  MissingClauseResult,
} from "@/types/contract";
import { get, patch } from "@/lib/api-client";

function mapDecisionEntry(
  data: MissingClauseDecisionEntryApiResponse
): MissingClauseDecisionEntry {
  return {
    decision: data.decision,
    decidedBy: data.decided_by,
    decidedAt: data.decided_at,
    overrideValue: data.override_value,
    justification: data.justification,
  };
}

function mapFinding(data: MissingClauseFindingApiResponse): MissingClauseFinding {
  return {
    id: data.id,
    category: data.category,
    explanation: data.explanation,
    expectedBecause: data.expected_because,
    status: data.status,
    stillMissing: data.still_missing,
    overrideValue: data.override_value,
    justification: data.justification,
    decidedBy: data.decided_by,
    decidedAt: data.decided_at,
    needsReReview: data.needs_re_review,
    reReviewReason: data.re_review_reason,
    decisions: data.decisions.map(mapDecisionEntry),
  };
}

// GET: the missing-clause findings for the contract's current committed clause
// run, merged with any decision an Editor has recorded (Story 204). A pure
// read — it never triggers extraction, classification or detection.
export async function getMissingClauses(
  contractId: string,
  visitorId?: string
): Promise<MissingClauseResult> {
  const data = await get<MissingClauseApiResponse>(
    `/api/contracts/${contractId}/missing-clauses`,
    {
      cache: "no-store",
      ...(visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}),
    }
  );
  return {
    analysisState: data.analysis_state,
    contractType: data.contract_type,
    findings: data.findings.map(mapFinding),
  };
}

export interface DecideMissingClauseInput {
  decision: DecisionType;
  // required together for "override"; must be omitted for accept/reject —
  // the backend rejects either mismatch with a 422
  overrideValue?: string;
  justification?: string;
}

// PATCH: record an Editor's Accept / Reject / Override decision on one
// missing-clause category. The category can contain spaces ("Governing
// Law"), so it's URL-encoded into the path. Returns nothing — callers
// re-fetch getMissingClauses() afterwards so status/needsReReview/history
// come back from the one place that actually computes them, instead of the
// UI re-deriving that merge logic itself.
export async function decideMissingClause(
  contractId: string,
  category: string,
  input: DecideMissingClauseInput
): Promise<void> {
  await patch(
    `/api/contracts/${contractId}/missing-clauses/${encodeURIComponent(category)}/decision`,
    {
      decision: input.decision,
      override_value: input.overrideValue ?? null,
      justification: input.justification ?? null,
    }
  );
}
