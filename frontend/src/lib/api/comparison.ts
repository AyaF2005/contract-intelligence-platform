import type {
  ComparedClause,
  ComparedClauseApiResponse,
  ComparedContract,
  ComparedContractApiResponse,
  ContractComparison,
  ContractComparisonApiResponse,
} from "@/types/contract";
import { get, ApiError } from "@/lib/api-client";
import { config } from "@/lib/config";

function mapContract(data: ComparedContractApiResponse): ComparedContract {
  return {
    contractId: data.contract_id,
    name: data.name,
    versionNumber: data.version_number,
  };
}

function mapClause(data: ComparedClauseApiResponse): ComparedClause {
  return {
    label: data.label,
    change: data.change,
    leftText: data.left_text,
    rightText: data.right_text,
    similarity: data.similarity,
    leftSegments: data.left_segments ?? [],
    rightSegments: data.right_segments ?? [],
  };
}

// Compares the clauses stored for each contract's current version. Both need
// their clauses extracted first, otherwise the API answers 409.
export async function compareContracts(
  leftId: string,
  rightId: string
): Promise<ContractComparison> {
  const data = await get<ContractComparisonApiResponse>(
    `/api/contracts/${leftId}/compare/${rightId}`,
    { cache: "no-store" }
  );
  return {
    left: mapContract(data.left),
    right: mapContract(data.right),
    summary: data.summary,
    changeSummary: data.change_summary,
    clauses: data.clauses.map(mapClause),
  };
}

// One contract against its own earlier self. With no versions named the API
// compares the previous version with the latest, which is what the page opens on.
export async function compareVersions(
  contractId: string,
  leftVersionId?: string,
  rightVersionId?: string
): Promise<ContractComparison> {
  const query = new URLSearchParams();
  if (leftVersionId) query.set("left", leftVersionId);
  if (rightVersionId) query.set("right", rightVersionId);

  const asked = query.toString();
  const suffix = asked ? `?${asked}` : "";
  const data = await get<ContractComparisonApiResponse>(
    `/api/contracts/${contractId}/versions/compare${suffix}`,
    { cache: "no-store" }
  );
  return {
    left: mapContract(data.left),
    right: mapContract(data.right),
    summary: data.summary,
    changeSummary: data.change_summary,
    clauses: data.clauses.map(mapClause),
  };
}

function filenameFrom(disposition: string | null, fallback: string): string {
  const named = disposition?.match(/filename="([^"]+)"/);
  return named ? named[1] : fallback;
}

// The report comes back as a file rather than JSON, so it is fetched as a blob
// and handed to the browser. Errors still arrive as JSON, same as every other call.
export async function downloadComparisonReport(
  leftId: string,
  rightId: string
): Promise<void> {
  const response = await fetch(
    `${config.apiBaseUrl}/api/contracts/${leftId}/compare/${rightId}/report`
  );

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new ApiError(
      typeof detail === "string" ? detail : response.statusText,
      response.status
    );
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filenameFrom(response.headers.get("content-disposition"), "comparison.html");
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
