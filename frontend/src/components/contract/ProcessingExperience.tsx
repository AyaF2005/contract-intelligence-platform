"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { getContractDetail } from "@/lib/api/contracts";
import { getStoredClauses } from "@/lib/api/clauses";
import { getRiskFindings } from "@/lib/api/risks";
import { useContractStatus } from "@/hooks/useContractStatus";
import type { Contract } from "@/types/contract";
import { contractTypeLabel } from "@/types/contract";

const POLL_INTERVAL_MS = 3000;

// The real, currently-tracked backend stages, in real pipeline order.
// "finalizing" is not a real backend stage - the backend never updates
// job.stage past "clauses" while risk analysis runs - it's an honest
// inference we show once real clause data confirms that stage is done
// but the job hasn't succeeded yet. It deliberately avoids implying a
// Health Score was generated here - Health Score is computed on demand,
// later, when someone opens that page, never during upload processing.
const STAGE_ORDER = [
  "extraction",
  "embedding",
  "dates",
  "summary",
  "classification",
  "clauses",
  "finalizing",
] as const;
type PipelineStage = (typeof STAGE_ORDER)[number];

const STAGE_LABELS: Record<PipelineStage, string> = {
  extraction: "Text Extraction",
  embedding: "Indexing",
  dates: "Contract Date Extraction",
  summary: "Summary Generation",
  classification: "Contract Classification",
  clauses: "Clause Extraction",
  finalizing: "Final Intelligence Review",
};

const STAGE_DESCRIPTIONS: Record<PipelineStage, string> = {
  extraction: "Reading the contract's real text so every later step has accurate content to work from.",
  embedding: "Breaking the contract into searchable sections that power AI Q&A.",
  dates: "Identifying effective, expiration, renewal, and notice dates without guessing missing calendar dates.",
  summary: "Generating a plain-language summary and extracting key fields.",
  classification: "Determining the contract's category and business purpose.",
  clauses: "Identifying and categorizing the contract's real clauses.",
  finalizing: "Reviewing clauses for risk exposure and missing protections. Health Score becomes available for review once this finishes.",
};

// Real categories the clause extraction model actually looks for
// (app/documents/enums.py ClauseCategory) - shown only while that stage
// is active, as real information about what it does.
const CLAUSE_CATEGORIES_PREVIEW = ["Termination", "Confidentiality", "Liability", "Indemnification"];

interface ActivityEvent {
  label: string;
  detail?: string;
  timestamp: Date;
}

interface DiscoveryItem {
  category: "Document" | "Clauses" | "Risks";
  label: string;
  value: string;
  isWarning?: boolean;
}

interface ProcessingExperienceProps {
  contractId: string;
  fileName: string;
}

function formatTime(date: Date): string {
  return date.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

export function ProcessingExperience({ contractId, fileName }: ProcessingExperienceProps) {
  const { jobStatus, isPolling } = useContractStatus(contractId, null);
  const [isExpanded, setIsExpanded] = useState(true);
  const wasCompleteRef = useRef(false);
  const [contract, setContract] = useState<Contract | null>(null);
  const [clauseCount, setClauseCount] = useState<number | null>(null);
  const [riskCount, setRiskCount] = useState<number | null>(null);
  const [highRiskCount, setHighRiskCount] = useState<number | null>(null);
  const [missingProtectionCount, setMissingProtectionCount] = useState<number | null>(null);
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [discoveries, setDiscoveries] = useState<DiscoveryItem[]>([]);
  const seenRef = useRef<Set<string>>(new Set());

  function logActivity(key: string, label: string, detail?: string) {
    if (seenRef.current.has(`activity-${key}`)) return;
    seenRef.current.add(`activity-${key}`);
    setActivity((prev) => [...prev, { label, detail, timestamp: new Date() }]);
  }

  function addDiscovery(key: string, item: DiscoveryItem) {
    if (seenRef.current.has(`discovery-${key}`)) return;
    seenRef.current.add(`discovery-${key}`);
    setDiscoveries((prev) => [...prev, item]);
  }

  useEffect(() => {
    logActivity("uploaded", "Contract uploaded");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (jobStatus) {
      logActivity(`stage-${jobStatus.stage}`, `${STAGE_LABELS[jobStatus.stage as PipelineStage] ?? jobStatus.stage} started`);
    }
    if (jobStatus?.status === "failed") {
      logActivity("failed", "Processing failed", jobStatus.errorMessage ?? undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobStatus?.stage, jobStatus?.status]);

  useEffect(() => {
    if (!isPolling && jobStatus?.status !== "running") return;
    let cancelled = false;

    async function fetchRealProgress() {
      try {
        const [detail, clauses] = await Promise.all([
          getContractDetail(contractId),
          getStoredClauses(contractId),
        ]);
        if (cancelled) return;

        setContract(detail);

        if (detail.pageCount !== null) {
          addDiscovery("pages", { category: "Document", label: "Pages", value: String(detail.pageCount) });
          logActivity("pages", `${detail.pageCount} pages extracted`);
        }
        if (detail.contractType !== null) {
          addDiscovery("type", { category: "Document", label: "Contract Type", value: contractTypeLabel(detail.contractType) });
          logActivity("type", "Contract type identified", contractTypeLabel(detail.contractType));
        }
        if (clauses.extractionRan) {
          setClauseCount(clauses.clauses.length);
          addDiscovery("clauses", { category: "Clauses", label: "Clauses Found", value: String(clauses.clauses.length) });
          logActivity("clauses", `${clauses.clauses.length} clauses found`);
        }
      } catch {
        // a failed poll just tries again next tick
      }
    }

    fetchRealProgress();
    const interval = setInterval(fetchRealProgress, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contractId, isPolling]);

  useEffect(() => {
    if (jobStatus?.status !== "succeeded" || riskCount !== null) return;
    let cancelled = false;

    async function fetchRealResults() {
      try {
        const findings = await getRiskFindings(contractId);
        if (cancelled) return;

        setRiskCount(findings.length);
        const high = findings.filter((f) => f.severity === "high").length;
        setHighRiskCount(high);
        const missing = findings.filter((f) => f.findingType === "missing_protection").length;
        setMissingProtectionCount(missing);

        addDiscovery("risks", {
          category: "Risks",
          label: "Risk Findings",
          value: String(findings.length),
          isWarning: findings.length > 0,
        });
        logActivity("risks", `${findings.length} risk findings identified`);
        logActivity("done", "Processing complete");
      } catch {
        // real risk data isn't critical to show completion - fail quietly
      }
    }

    fetchRealResults();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contractId, jobStatus?.status, riskCount]);

  const currentStageIndex = jobStatus
    ? clauseCount !== null && jobStatus.status === "running"
      ? STAGE_ORDER.indexOf("finalizing")
      : STAGE_ORDER.indexOf(jobStatus.stage as PipelineStage)
    : -1;

  const isFailed = jobStatus?.status === "failed";
  const isComplete = jobStatus?.status === "succeeded";

  useEffect(() => {
    if (isComplete && !wasCompleteRef.current) {
      wasCompleteRef.current = true;
      setIsExpanded(false);
    }
  }, [isComplete]);

  const progressPercent = isComplete
    ? 100
    : currentStageIndex >= 0
      ? Math.round(((currentStageIndex + 0.5) / STAGE_ORDER.length) * 100)
      : 0;

  const displayFileName = contract?.name || fileName || "Untitled contract";

  const narrative: string[] = [];
  if (contract?.contractType) narrative.push(`Contract classified as ${contractTypeLabel(contract.contractType)}`);
  if (clauseCount !== null) narrative.push(`${clauseCount} clause${clauseCount === 1 ? "" : "s"} extracted and categorized`);
  if (riskCount !== null) {
    narrative.push(
      riskCount > 0 ? `${riskCount} risk finding${riskCount === 1 ? "" : "s"} identified` : "No risk findings identified"
    );
  }
  if (isComplete) narrative.push("Contract ready for review");

  if (isFailed) {
    return (
      <div className="mx-auto max-w-[1200px] rounded-2xl border border-danger-200 bg-white p-6">
        <span className="inline-block rounded-full bg-neutral-100 px-3 py-1.5 text-xs text-neutral-600">
          {displayFileName}
        </span>
        <p className="mt-4 text-sm text-danger-700">
          {jobStatus?.errorMessage ?? "Processing failed unexpectedly."}
        </p>
      </div>
    );
  }

  if (isComplete && !isExpanded) {
    return (
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#86efac] bg-[#ecfdf5] px-6 py-4">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <span className="max-w-[280px] truncate text-sm font-medium text-neutral-900" title={displayFileName}>
            {displayFileName}
          </span>
          <span className="rounded-full bg-green-600 px-2.5 py-1 text-xs font-semibold text-white">
            ✅ Complete
          </span>
          <span className="text-sm text-green-800">
            {clauseCount ?? 0} Clauses
            {riskCount !== null && ` · ${riskCount} Risks`}
            {missingProtectionCount !== null && missingProtectionCount > 0 &&
              ` · ${missingProtectionCount} Missing Protection${missingProtectionCount > 1 ? "s" : ""}`}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setIsExpanded(true)}
            className="text-xs font-medium text-primary-600 hover:underline"
          >
            View Processing Details →
          </button>
          <Link
            href={`/contracts/${contractId}`}
            className="flex h-9 items-center rounded-md bg-primary-600 px-3 text-xs font-medium text-white hover:bg-primary-700"
          >
            Open Contract Workspace
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1200px] rounded-2xl border border-neutral-200 bg-white p-8">
      {/* File badge */}
      <div className="flex items-center justify-between gap-3">
        <span
          className="min-w-0 max-w-[70%] truncate rounded-full bg-neutral-100 px-3 py-1.5 text-xs text-neutral-600"
          title={displayFileName}
        >
          {displayFileName}
        </span>
        {isComplete && (
          <button
            onClick={() => setIsExpanded(false)}
            className="shrink-0 text-xs font-medium text-neutral-500 hover:underline"
          >
            Collapse ↑
          </button>
        )}
      </div>

      {/* Hero */}
      <div className="mt-4">
        {isComplete ? (
          <h1 className="text-3xl font-bold leading-tight text-neutral-900">Analysis Complete</h1>
        ) : (
          <h1 className="text-3xl font-bold leading-tight text-neutral-900">
            Step {Math.max(currentStageIndex + 1, 1)} of {STAGE_ORDER.length}
          </h1>
        )}
        {!isComplete && currentStageIndex >= 0 && (
          <p className="mt-1 text-[22px] font-semibold text-neutral-700">
            {STAGE_LABELS[STAGE_ORDER[currentStageIndex]]}
          </p>
        )}

        <div className="mt-4 h-1.5 w-full max-w-[600px] overflow-hidden rounded-full bg-neutral-200">
          <div
            className="h-full rounded-full bg-primary-500 transition-all duration-500"
            style={{ width: `${progressPercent}%` }}
          />
        </div>
      </div>

      {/* Processing timeline */}
      <div className="relative mt-8 space-y-2 pl-7">
        <div className="absolute bottom-3 left-[11px] top-3 w-0.5 rounded-full bg-neutral-200" />
        {STAGE_ORDER.map((stage, i) => {
          const isDone = i < currentStageIndex || isComplete;
          const isCurrent = i === currentStageIndex && !isComplete;

          if (isCurrent) {
            return (
              <div
                key={stage}
                className="relative rounded-2xl border-2 border-primary-500 bg-gradient-to-br from-primary-50 to-white p-5 shadow-[0_4px_20px_rgba(1,96,254,0.1)]"
              >
                <span className="glow-pulse absolute -left-[30px] top-6 h-5 w-5 rounded-full bg-primary-500 ring-4 ring-white" />
                <div className="flex items-center gap-2">
                  <p className="text-base font-semibold text-neutral-900">{STAGE_LABELS[stage]}</p>
                  <span className="rounded-full bg-primary-500 px-2.5 py-1 text-[11px] font-semibold text-white">
                    ACTIVE
                  </span>
                </div>
                <p className="mt-1.5 text-sm text-neutral-600">{STAGE_DESCRIPTIONS[stage]}</p>
                {stage === "clauses" && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {CLAUSE_CATEGORIES_PREVIEW.map((category) => (
                      <span
                        key={category}
                        className="rounded-full border border-primary-200 bg-white px-2.5 py-1.5 text-xs font-medium text-primary-700"
                      >
                        {category}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            );
          }

          if (isDone) {
            return (
              <div key={stage} className="relative flex items-center justify-between rounded-xl px-4 py-3.5 text-sm">
                <span className="absolute -left-7 top-4 flex h-5 w-5 items-center justify-center rounded-full bg-green-500 text-[10px] font-bold text-white ring-4 ring-white">
                  ✓
                </span>
                <div>
                  <p className="font-semibold text-neutral-800">{STAGE_LABELS[stage]}</p>
                  <p className="text-xs text-neutral-500">{STAGE_DESCRIPTIONS[stage]}</p>
                </div>
              </div>
            );
          }

          return (
            <div key={stage} className="relative px-4 py-2.5 text-sm text-neutral-400">
              <span className="absolute -left-7 top-3.5 h-5 w-5 rounded-full border-2 border-neutral-300 bg-white ring-4 ring-white" />
              {STAGE_LABELS[stage]}
            </div>
          );
        })}
      </div>

      {/* Metrics row */}
      <div className="mt-8 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <MetricCard label="Pages" value={contract?.pageCount ?? "-"} />
        <MetricCard label="Type" value={contract?.contractType ? contractTypeLabel(contract.contractType) : "-"} />
        <MetricCard label="Clauses" value={clauseCount ?? "-"} />
        <MetricCard label="Risks" value={riskCount ?? "-"} />
      </div>

      {/* Understanding Your Contract */}
      {narrative.length > 0 && (
        <div className="mt-8 rounded-[20px] border border-neutral-200 bg-white p-6">
          <h2 className="text-[28px] font-bold text-neutral-900">Understanding Your Contract</h2>
          <ul className="mt-4 space-y-4">
            {narrative.map((line, i) => (
              <li key={i} className="text-base text-neutral-700">
                ✓ {line}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Discoveries + Activity */}
      <div className="mt-8 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="min-h-[280px] rounded-[20px] border border-neutral-200 bg-white p-6">
          <h2 className="text-[28px] font-bold text-neutral-900">Live Discoveries</h2>
          {discoveries.length === 0 ? (
            <div className="mt-4 flex h-[180px] flex-col items-center justify-center text-center">
              <p className="text-sm font-medium text-neutral-400">Waiting for analysis results...</p>
              <p className="mt-1 text-xs text-neutral-400">Discoveries will appear as processing continues.</p>
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-2 gap-3">
              {discoveries.map((item, i) => (
                <div
                  key={i}
                  className={`flex h-[90px] flex-col justify-center rounded-xl border p-3 ${
                    item.isWarning ? "border-amber-200 bg-amber-50" : "border-neutral-200 bg-white"
                  }`}
                >
                  <p className={`text-xs font-medium ${item.isWarning ? "text-amber-700" : "text-neutral-500"}`}>
                    {item.isWarning ? "⚠" : "✓"} {item.label}
                  </p>
                  <p className="mt-1 text-lg font-bold text-neutral-900">{item.value}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="min-h-[280px] rounded-[20px] border border-neutral-200 bg-white p-6">
          <h2 className="text-[28px] font-bold text-neutral-900">Activity Feed</h2>
          <ul className="mt-4 space-y-3">
            {activity.map((event, i) => (
              <li key={i} className="text-sm text-neutral-600">
                <span className="font-medium text-neutral-900">{formatTime(event.timestamp)}</span> {event.label}
                {event.detail && <span className="text-neutral-400"> - {event.detail}</span>}
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Completion */}
      {isComplete && (
        <div className="mt-8 rounded-2xl border border-[#86efac] bg-[#ecfdf5] p-6">
          <h2 className="text-[30px] font-bold text-green-900">✅ Contract Intelligence Complete</h2>
          <p className="mt-2 text-base text-green-800">
            {clauseCount ?? 0} clauses extracted
            {riskCount !== null && ` · ${riskCount} risk findings`}
            {highRiskCount !== null && highRiskCount > 0 && ` (${highRiskCount} high severity)`}
            {missingProtectionCount !== null && missingProtectionCount > 0 &&
              ` · ${missingProtectionCount} missing protection${missingProtectionCount > 1 ? "s" : ""}`}
            {" · "}Health Score now available for review
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <Link
              href={`/contracts/${contractId}`}
              className="flex h-11 items-center rounded-md bg-primary-600 px-4 text-sm font-medium text-white hover:bg-primary-700"
            >
              Open Contract Workspace
            </Link>
            <Link
              href={`/contracts/${contractId}/approval-review`}
              className="text-xs font-medium text-primary-700 hover:underline"
            >
              Generate Approval Package →
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}

function MetricCard({ label, value }: { label: string; value: string | number }) {
  // Numbers and short values stay large on one line; longer text values
  // (like a full contract type name) shrink further and are allowed to
  // wrap to two lines instead of being truncated with an ellipsis.
  const length = String(value).length;
  const sizeClass = typeof value === "number" || length <= 4
    ? "text-[36px] leading-tight"
    : length <= 10
      ? "text-xl leading-tight"
      : "text-base leading-snug";
  return (
    <div className="flex h-[104px] w-full flex-col justify-center overflow-hidden rounded-2xl border border-neutral-200 bg-white p-3.5">
      <p className={`line-clamp-2 font-bold text-neutral-900 ${sizeClass}`} title={String(value)}>
        {value}
      </p>
      <p className="mt-1 text-xs uppercase tracking-wide text-neutral-500">{label}</p>
    </div>
  );
}
