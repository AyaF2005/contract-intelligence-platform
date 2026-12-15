"use client";

import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import {
  ContractNotFoundError,
  getContractDates,
  getContractDetail,
} from "@/lib/api/contracts";
import { getStoredClauses } from "@/lib/api/clauses";
import { getVisitorId } from "@/lib/api-client";
import { ContractDetailView } from "@/components/contract/ContractDetailView";
import type { Contract, ClauseExtractionResult } from "@/types/contract";
import type { ContractDateItem } from "@/types/deadline";

export default function ContractDetailPage() {
  const { contractId: id } = useParams<{ contractId: string }>();
  const searchParams = useSearchParams();

  const initialPage = searchParams.get("page")
    ? Number(searchParams.get("page"))
    : undefined;
  const initialHighlight = searchParams.get("highlight") ?? undefined;
  // Set when viewing a superseded contract version.
  const versionId = searchParams.get("version") ?? undefined;

  const [contract, setContract] = useState<Contract | null>(null);
  const [clauses, setClauses] = useState<ClauseExtractionResult>({
    extractionRan: false,
    clauses: [],
  });
  const [dates, setDates] = useState<ContractDateItem[]>([]);
  const [notFoundError, setNotFoundError] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      console.log("DEBUG detail page:", { id, visitorId: getVisitorId() });
      try {
        const contractResult = await getContractDetail(id);
        if (cancelled) return;
        setContract(contractResult);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ContractNotFoundError) {
          setNotFoundError(true);
        }
        setLoading(false);
        return;
      }

      try {
        const [clauseResult, dateResult] = await Promise.all([
          getStoredClauses(id, versionId),
          getContractDates(id),
        ]);
        if (cancelled) return;
        setClauses(clauseResult);
        setDates(dateResult);
      } catch {
        // The contract page should remain available if one optional
        // analysis result cannot be loaded.
      }

      if (!cancelled) setLoading(false);
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [id, versionId]);

  if (notFoundError) {
    return (
      <div className="mx-auto max-w-xl px-6 py-16 text-center">
        <h1 className="text-xl font-semibold text-neutral-900">Contract not found</h1>
        <p className="mt-2 text-neutral-600">This contract doesn&apos;t exist, or you don&apos;t have access to it.</p>
      </div>
    );
  }

  if (loading || !contract) {
    return null;
  }

  return (
    <ContractDetailView
      contract={contract}
      clauses={clauses}
      dates={dates}
      initialPage={initialPage}
      initialHighlight={initialHighlight}
      versionId={versionId}
    />
  );
}