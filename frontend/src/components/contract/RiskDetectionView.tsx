"use client";
import { useState } from "react";
import Link from "next/link";
import Card from "@/components/Card";
import { RiskFindingsTable, type FilterOption } from "@/components/contract/RiskFindingsTable";
import type { Contract, RiskFinding, RiskDecisionType, RiskAuditEntry } from "@/types/contract";
import { updateRiskFindingStatus, getRiskAuditLog } from "@/lib/api/risks";
import { RiskAuditTrail } from "@/components/contract/RiskAuditTrail";
import { RiskDetailsDrawer } from "@/components/contract/RiskDetailsDrawer";

interface RiskDetectionViewProps {
  contract: Contract;
  findings: RiskFinding[];
  auditEntries: RiskAuditEntry[];
  initialFindingId?: string;
}

function StatItem({ value, label, color }: { value: string; label: string; color: string }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <span className={`text-2xl font-bold ${color}`}>{value}</span>
      <span className="text-sm text-neutral-500">{label}</span>
    </div>
  );
}

const filterOptions: { value: FilterOption; label: string }[] = [
  { value: "all", label: "All" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

export function RiskDetectionView({ contract, findings: initialFindings, auditEntries: initialAuditEntries, initialFindingId }: RiskDetectionViewProps) {
  const [findings, setFindings] = useState<RiskFinding[]>(initialFindings);
  const [auditEntries, setAuditEntries] = useState<RiskAuditEntry[]>(initialAuditEntries);
  const [activeFilter, setActiveFilter] = useState<FilterOption>("all");
  const [pendingActionId, setPendingActionId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(initialFindingId ?? null);


  async function handleAction(
    findingId: string,
    decision: RiskDecisionType,
    replacementWording: string | null = null
  ) {
    setPendingActionId(findingId);
    setActionError(null);
    try {
      const updated = await updateRiskFindingStatus(contract.id, findingId, decision, replacementWording);
      setFindings((current) =>
        current.map((f) => (f.id === findingId ? updated : f))
      );
      const refreshedLog = await getRiskAuditLog(contract.id);
      setAuditEntries(refreshedLog);
    } catch {
      setActionError("Something went wrong updating this finding. Please try again.");
    } finally {
      setPendingActionId(null);
    }
  }


  const highCount = findings.filter((f) => f.severity === "high").length;
  const mediumCount = findings.filter((f) => f.severity === "medium").length;
  const lowCount = findings.filter((f) => f.severity === "low").length;
  const openCount = findings.filter((f) => f.status === "open").length;
  const resolvedCount = findings.filter((f) => f.status !== "open").length;
  const resolvedPercent =
    findings.length > 0 ? Math.round((resolvedCount / findings.length) * 100) : 0;

  const searchedFindings = searchQuery.trim()
    ? findings.filter(
        (f) =>
          f.category.toLowerCase().includes(searchQuery.toLowerCase()) ||
          f.explanation.toLowerCase().includes(searchQuery.toLowerCase())
      )
    : findings;

  const selectedFinding = findings.find((f) => f.id === selectedFindingId) ?? null;

  // A real, honest estimate: reviewing an open finding (reading it, deciding,
  // possibly drafting an override) takes longer than a resolved one that
  // just needs a glance.
  const estimatedReviewMinutes = openCount * 2;
  
  return (
    <div className="p-6">
      <Link
        href={`/contracts/${contract.id}`}
        className="text-sm text-neutral-500 hover:underline"
      >
        ← Back to {contract.name}
      </Link>
      <h1 className="mt-2 text-lg font-bold text-neutral-900">Risk Detection</h1>
      <p className="mt-1 text-sm text-neutral-500">
        {contract.fileName}
      </p>

      <Card className="mt-4" padding="md">
        <h2 className="text-sm font-semibold text-neutral-900">Contract Risk Overview</h2>
        <div className="mt-3 flex flex-wrap gap-10">
          <StatItem value={String(findings.length)} label="Risks identified" color="text-neutral-900" />
          <StatItem value={String(highCount)} label="High risks" color="text-danger-600" />
          <StatItem value={String(mediumCount)} label="Medium risks" color="text-amber-600" />
          <StatItem value={String(lowCount)} label="Low risks" color="text-green-600" />
          <StatItem value={`${resolvedPercent}%`} label="resolved" color="text-primary-600" />
          {openCount > 0 && (
            <StatItem
              value={`~${estimatedReviewMinutes} min`}
              label="estimated review time"
              color="text-neutral-900"
            />
          )}
        </div>
      </Card>

      <Card className="mt-4" padding="sm">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex gap-2">
            {filterOptions.map((option) => {
              const count =
                option.value === "all" ? findings.length : findings.filter((f) => f.severity === option.value).length;
              return (
                <button
                  key={option.value}
                  onClick={() => setActiveFilter(option.value)}
                  className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                    activeFilter === option.value
                      ? "bg-primary-100 text-primary-700"
                      : "text-neutral-500 hover:bg-neutral-100"
                  }`}
                >
                  {option.label} ({count})
                </button>
              );
            })}
          </div>
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search risks..."
            className="ml-auto w-56 rounded-md border border-neutral-200 px-3 py-1.5 text-sm focus:border-primary-500 focus:outline-none"
          />
        </div>
      </Card>

      {actionError && (
        <div className="mt-4 rounded-md border border-danger-200 bg-danger-50 px-4 py-3 text-sm text-danger-700">
          {actionError}
        </div>
      )}

      <Card className="mt-4" padding="none">
        <RiskFindingsTable
          findings={searchedFindings}
          activeFilter={activeFilter}
          onAction={handleAction}
          pendingActionId={pendingActionId}
          onSelectFinding={setSelectedFindingId}
        />
      </Card>

      <Card className="mt-4" padding="none">
        <RiskAuditTrail entries={auditEntries} />
      </Card>

      <RiskDetailsDrawer
        finding={selectedFinding}
        contractId={contract.id}
        onClose={() => setSelectedFindingId(null)}
        onAction={handleAction}
        pendingActionId={pendingActionId}
      />
    </div>
  );
}

