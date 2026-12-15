import type {
  Contract,
  ContractApiResponse,
  ContractJobApiResponse,
  ContractJobStatus,
  ContractTextApiResponse,
  ContractTextPage,
  DocumentUrl,
  DocumentUrlApiResponse,
  ContractType,
  ContractTypeApiResponse,
  ContractIntelligenceSummary,
  ContractIntelligenceSummaryApiResponse,
} from "@/types/contract";
import type { ContractDateItem } from "@/types/deadline";
import {
  ApiError,
  del,
  get,
  patch,
  post,
} from "@/lib/api-client";
import { config } from "@/lib/config";

export function toAbsoluteUrl(url: string): string {
  // Azure Blob URLs are already fully-qualified. Local storage returns a
  // bare path (e.g. /api/files/...), which the browser would otherwise
  // resolve against the frontend's own origin instead of the API's.
  return url.startsWith("/") ? `${config.apiBaseUrl}${url}` : url;
}

export class ContractNotFoundError extends Error {
  constructor(id: string) {
    super(`Contract not found: ${id}`);
    this.name = "ContractNotFoundError";
  }
}

function mapContractResponse(data: ContractApiResponse): Contract {
  const version = data.current_version;
  return {
    id: data.id,
    name: data.name,
    status: data.status,
    contractType: data.contract_type,
    contractTypeSource: data.contract_type_source,
    processingStatus: version.processing_status,
    uploadedBy: version.uploaded_by,
    uploadDate: version.uploaded_at,
    fileName: version.file_name,
    fileUrl: version.file_url,
    fileSizeBytes: version.file_size_bytes,
    pageCount: version.page_count,
    versionNumber: version.version_number,
    errorMessage: version.error_message,
    versions: (data.versions ?? []).map((entry) => ({
      versionId: entry.version_id,
      versionNumber: entry.version_number,
      fileName: entry.file_name,
      uploadedAt: entry.uploaded_at,
      processingStatus: entry.processing_status,
    })),
  };
}

function mapJobResponse(job: ContractJobApiResponse): ContractJobStatus {
  return {
    stage: job.stage,
    status: job.status,
    errorMessage: job.error_message,
  };
}

export async function getContractDetail(id: string, visitorId?: string): Promise<Contract> {
  try {
    const data = await get<ContractApiResponse>(`/api/contracts/${id}`, {
      cache: "no-store",
      ...(visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}),
    });
    return mapContractResponse(data);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      throw new ContractNotFoundError(id);
    }
    throw err;
  }
}

export async function deleteContract(id: string): Promise<void> {
  await del<void>(`/api/contracts/${id}`);
}

export async function updateContractType(
  id: string,
  contractType: ContractType
): Promise<ContractTypeApiResponse> {
  return patch<ContractTypeApiResponse>(`/api/contracts/${id}/type`, {
    contract_type: contractType,
  });
}

export async function getLatestJobStatus(contractId: string): Promise<ContractJobStatus | null> {
    try {
      const job = await get<ContractJobApiResponse>(
        `/api/contracts/${contractId}/status`,
        { cache: "no-store" }
      );
      return mapJobResponse(job);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        return null;
      }
      throw err;
    }
}

function mapTextResponse(data: ContractTextApiResponse): ContractTextPage {
  return {
    page: data.page,
    totalPages: data.total_pages,
    chunks: data.items.map((item) => ({
      pageNumber: item.page_number,
      text: item.text,
    })),
  };
}

export async function getContractText(
  id: string,
  page: number,
  pageSize: number = 1
): Promise<ContractTextPage> {
  const data = await get<ContractTextApiResponse>(
    `/api/contracts/${id}/text?page=${page}&page_size=${pageSize}`
  );
  return mapTextResponse(data);
}


function mapDocumentUrlResponse(data: DocumentUrlApiResponse): DocumentUrl {
  return {
    url: data.url,
    expiresAt: data.expires_at,
  };
}

export async function getDocumentUrl(
  id: string,
  download: boolean = false,
  versionId?: string
): Promise<DocumentUrl> {
  const query = new URLSearchParams();
  if (download) query.set("download", "true");
  if (versionId) query.set("version", versionId);

  const asked = query.toString();
  const data = await get<DocumentUrlApiResponse>(
    `/api/contracts/${id}/document-url${asked ? `?${asked}` : ""}`
  );
  return mapDocumentUrlResponse(data);
}

// GET: real health score, risk level, and expiry countdown for a batch of
// contracts - additive, used by the Contracts list page only.
export async function getContractIntelligenceSummaries(
  contractIds: string[]
): Promise<Record<string, ContractIntelligenceSummary>> {
  if (contractIds.length === 0) return {};
  const params = new URLSearchParams({ ids: contractIds.join(",") });
  const data = await get<{ items: ContractIntelligenceSummaryApiResponse[] }>(
    `/api/contracts/intelligence-summary?${params.toString()}`
  );
  const byId: Record<string, ContractIntelligenceSummary> = {};
  for (const item of data.items) {
    byId[item.contract_id] = {
      contractId: item.contract_id,
      healthScore: item.health_score,
      riskLevel: item.risk_level,
      expiryDate: item.expiry_date,
      expiryDays: item.expiry_days,
    };
  }
  return byId;
}

export async function getContractDates(
  id: string,
  visitorId?: string
): Promise<ContractDateItem[]> {
  return get<ContractDateItem[]>(
    `/api/contracts/${id}/dates`,
    {
      cache: "no-store",
      ...(visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}),
    }
  );
}

export interface VersionCandidate {
  contractId: string;
  name: string;
  nextVersion: number;
  reason: string;
  certain: boolean;
}

interface VersionCandidateApiResponse {
  candidate: {
    contract_id: string;
    name: string;
    next_version: number;
    reason: string;
    certain: boolean;
  } | null;
}

// Asked before a file is uploaded, so a yes can go straight to the versions
// endpoint. null is the ordinary answer -- most uploads are new contracts.
export async function getVersionCandidate(
  fileName: string
): Promise<VersionCandidate | null> {
  try {
    const data = await get<VersionCandidateApiResponse>(
      `/api/contracts/version-candidate?filename=${encodeURIComponent(fileName)}`,
      { cache: "no-store" }
    );
    if (data.candidate === null) return null;

    return {
      contractId: data.candidate.contract_id,
      name: data.candidate.name,
      nextVersion: data.candidate.next_version,
      reason: data.candidate.reason,
      certain: data.candidate.certain,
    };
  } catch {
    // the check is a convenience; failing it should never block an upload
    return null;
  }
}


export interface SimilarContract {
  contractId: string;
  name: string;
  nextVersion: number;
  reason: string;
}

interface SimilarContractApiResponse {
  similar: {
    contract_id: string;
    name: string;
    next_version: number;
    reason: string;
  } | null;
}

// Asked once a contract has been read, so it can be matched on its clauses and
// parties rather than its filename. null is the ordinary answer.
export async function getSimilarContract(
  contractId: string
): Promise<SimilarContract | null> {
  try {
    const data = await get<SimilarContractApiResponse>(
      `/api/contracts/${contractId}/similar`,
      { cache: "no-store" }
    );
    if (data.similar === null) return null;

    return {
      contractId: data.similar.contract_id,
      name: data.similar.name,
      nextVersion: data.similar.next_version,
      reason: data.similar.reason,
    };
  } catch {
    // the check is a convenience; failing it should never break the page
    return null;
  }
}

// Moves this contract into another as its next version and deletes it.
export async function attachAsVersion(
  contractId: string,
  targetContractId: string
): Promise<void> {
  await post(`/api/contracts/${contractId}/attach-to/${targetContractId}`, {});
}
