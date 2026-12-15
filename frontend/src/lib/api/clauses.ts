import type {
  Clause,
  ClauseApiResponse,
  ClauseExtractionResult,
  ClauseListApiResponse,
} from "@/types/contract";
import { get, post } from "@/lib/api-client";

function mapClause(data: ClauseApiResponse): Clause {
  return {
    rawType: data.raw_type,
    category: data.category ?? null,
    text: data.text,
    pageNumber: data.page_number ?? null,
  };
}

function mapResult(data: ClauseListApiResponse): ClauseExtractionResult {
  return {
    clauses: data.clauses.map(mapClause),
    extractionRan: data.extraction_ran,
  };
}

// GET: returns the clauses already stored for the contract's current version,
// plus whether a run has ever completed. Never runs the model.
export async function getStoredClauses(
  contractId: string,
  versionId?: string,
  visitorId?: string
): Promise<ClauseExtractionResult> {
  const suffix = versionId ? `?version=${encodeURIComponent(versionId)}` : "";
  const data = await get<ClauseListApiResponse>(
    `/api/contracts/${contractId}/clauses${suffix}`,
    {
      cache: "no-store",
      ...(visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}),
    }
  );
  return mapResult(data);
}

// POST: runs LLM clause extraction, replaces the stored clauses, returns them.
export async function extractClauses(
  contractId: string
): Promise<ClauseExtractionResult> {
  const data = await post<ClauseListApiResponse>(
    `/api/contracts/${contractId}/clauses`,
    {}
  );
  return mapResult(data);
}