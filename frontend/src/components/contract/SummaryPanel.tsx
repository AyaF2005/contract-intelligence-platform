"use client";

import { useEffect, useState } from "react";
import Card from "@/components/Card";
import EmptyState from "@/components/EmptyState";
import Spinner from "@/components/Spinner";
import { useToast } from "@/components/ToastProvider";
import { ApiError } from "@/lib/api-client";
import { generateContractSummary, getContractSummary } from "@/lib/api/summary";
import { SummaryFieldCard } from "@/components/contract/SummaryFieldCard";
import { SUMMARY_FIELD_ORDER } from "@/types/contract";
import type { ContractSummary, SummaryField } from "@/types/contract";

interface SummaryPanelProps {
  contractId: string;
  isReady: boolean;
  onJumpToSource: (page: number) => void;
}

export function SummaryPanel({ contractId, isReady, onJumpToSource }: SummaryPanelProps) {
  const [summary, setSummary] = useState<ContractSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);
  const toast = useToast();

  useEffect(() => {
    if (!isReady) {
      setIsLoading(false);
      return;
    }

    let cancelled = false;
    setIsLoading(true);

    getContractSummary(contractId)
      .then((result) => {
        if (!cancelled) setSummary(result);
      })
      .catch((err) => {
        if (!cancelled) {
          toast.error(
            err instanceof ApiError ? err.message : "Couldn't load the contract summary."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contractId, isReady]);

  function handleGenerate() {
    setIsGenerating(true);
    generateContractSummary(contractId)
      .then((result) => {
        setSummary(result);
        toast.success("Summary generated.");
      })
      .catch((err) => {
        toast.error(
          err instanceof ApiError ? err.message : "Couldn't generate the summary."
        );
      })
      .finally(() => setIsGenerating(false));
  }

  function handleFieldUpdated(updated: SummaryField) {
    setSummary((prev) =>
      prev
        ? {
            ...prev,
            fields: prev.fields.map((f) => (f.key === updated.key ? updated : f)),
          }
        : prev
    );
  }

  if (!isReady) {
    return (
      <Card className="mt-4" padding="none">
        <EmptyState
          title="Summary not available yet"
          description="This contract hasn't finished processing. The AI summary will appear here once it's ready."
        />
      </Card>
    );
  }

  if (isLoading) {
    return (
      <Card className="mt-4" padding="md">
        <div className="flex items-center justify-center gap-2 py-8 text-sm text-neutral-500">
          <Spinner size="sm" />
          Generating summary…
        </div>
      </Card>
    );
  }

  if (!summary) {
    return (
      <Card className="mt-4" padding="none">
        <EmptyState
          title="No summary yet"
          description="This contract hasn't been summarized yet."
          actionLabel={isGenerating ? "Generating…" : "Generate Summary"}
          onAction={isGenerating ? undefined : handleGenerate}
        />
      </Card>
    );
  }

  return (
    <Card className="mt-4" padding="md">
      <h2 className="text-sm font-semibold text-neutral-900">AI Summary</h2>
      <p className="mt-2 text-sm leading-relaxed text-neutral-700">
        {summary.summaryText}
      </p>

      <h3 className="mt-6 text-sm font-semibold text-neutral-900">Extracted Fields</h3>
      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        {SUMMARY_FIELD_ORDER.map((key) => {
          const field = summary.fields.find((f) => f.key === key);
          if (!field) return null;
          return (
            <SummaryFieldCard
              key={key}
              contractId={contractId}
              field={field}
              onUpdated={handleFieldUpdated}
              onJumpToSource={onJumpToSource}
            />
          );
        })}
      </div>
    </Card>
  );
}
