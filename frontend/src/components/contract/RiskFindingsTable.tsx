"use client";
import type { RiskFinding, RiskSeverity, RiskDecisionType } from "@/types/contract";
import { useState } from "react";

export type FilterOption = "all" | RiskSeverity;

interface RiskFindingsTableProps {
  findings: RiskFinding[];
  activeFilter: FilterOption;
  onAction: (
    findingId: string,
    decision: RiskDecisionType,
    replacementWording?: string | null
  ) => void;
  pendingActionId: string | null;
  onSelectFinding?: (findingId: string) => void;
}

const severityOrder: Record<RiskSeverity, number> = {
  high: 0,
  medium: 1,
  low: 2,
};

const severityStyles: Record<RiskSeverity, string> = {
  high: "bg-danger-50 text-danger-700 border-danger-200",
  medium: "bg-amber-50 text-amber-700 border-amber-200",
  low: "bg-neutral-50 text-neutral-600 border-neutral-200",
};

function SeverityBadge({ severity }: { severity: RiskSeverity }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-3 py-1 text-sm font-semibold capitalize ${severityStyles[severity]}`}
    >
      {severity}
    </span>
  );
}

function StatusBadge({ status }: { status: RiskFinding["status"] }) {
  const label = status === "open" ? "Open" : status;
  const style =
    status === "open"
      ? "bg-primary-50 text-primary-700"
      : status === "accepted"
        ? "bg-green-50 text-green-700"
        : status === "overridden"
          ? "bg-purple-50 text-purple-700"
          : "bg-neutral-100 text-neutral-600";
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${style}`}>
      {label}
    </span>
  );
}

export function RiskFindingsTable({ findings, activeFilter, onAction, pendingActionId, onSelectFinding }: RiskFindingsTableProps) {
  const [overridingId, setOverridingId] = useState<string | null>(null);
  const [overrideDraft, setOverrideDraft] = useState("");
  const filtered =
    activeFilter === "all"
      ? findings
      : findings.filter((f) => f.severity === activeFilter);

  const sorted = [...filtered].sort(
    (a, b) => severityOrder[a.severity] - severityOrder[b.severity]
  );

  if (sorted.length === 0) {
    return (
      <div className="p-6 text-sm text-neutral-500">
        No risk findings match this filter.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-neutral-200">
            <th className="px-4 py-3 text-xs font-bold uppercase tracking-wide text-neutral-700">Severity</th>
            <th className="px-4 py-3 text-xs font-bold uppercase tracking-wide text-neutral-700">Risk</th>
            <th className="px-4 py-3 text-xs font-bold uppercase tracking-wide text-neutral-700">Recommendation</th>
            <th className="px-4 py-3 text-xs font-bold uppercase tracking-wide text-neutral-700">Status</th>
            <th className="px-4 py-3 text-xs font-bold uppercase tracking-wide text-neutral-700">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-neutral-200">
          {sorted.map((finding) => (
            <tr key={finding.id}>
              <td className="px-4 py-3 align-top">
                <SeverityBadge severity={finding.severity} />
              </td>
              <td className="max-w-xs px-4 py-3 align-top">
                <button
                  onClick={() => onSelectFinding?.(finding.id)}
                  className="block w-full text-left hover:underline"
                >
                  <p className="truncate font-medium text-neutral-900">{finding.category}</p>
                  <p className="truncate text-neutral-500">{finding.explanation}</p>
                </button>
              </td>
              <td className="max-w-xs px-4 py-3 align-top">
                <p className="truncate text-primary-600">
                  {finding.status === "overridden"
                    ? finding.replacementWording
                    : finding.suggestedWording ?? "No recommendation provided."}
                </p>
              </td>
              <td className="px-4 py-3 align-top">
                <StatusBadge status={finding.status} />
              </td>
              <td className="px-4 py-3 align-top">
                {overridingId === finding.id ? (
                  <div className="flex flex-col gap-2">
                    <textarea
                      value={overrideDraft}
                      onChange={(e) => setOverrideDraft(e.target.value)}
                      placeholder="Enter replacement wording..."
                      className="w-48 rounded-md border border-neutral-200 p-2 text-xs"
                      rows={3}
                    />

                    <div className="flex gap-1.5">
                      <button
                        onClick={() => {
                          onAction(finding.id, "override", overrideDraft);
                          setOverridingId(null);
                          setOverrideDraft("");
                        }}
                        disabled={pendingActionId === finding.id}
                        className="rounded-md bg-primary-600 px-2 py-1 text-xs text-white hover:bg-primary-700 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Save
                      </button>
                      <button
                        onClick={() => {
                          setOverridingId(null);
                          setOverrideDraft("");
                        }}
                        className="rounded-md border border-neutral-200 px-2 py-1 text-xs text-neutral-600 hover:bg-neutral-50"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : finding.status === "open" ? (
                  <div className="flex gap-1.5">
                    <button
                      onClick={() => onAction(finding.id, "accept")}
                      disabled={pendingActionId === finding.id}
                      title="Accept"
                      className="rounded-md border border-green-200 bg-green-50 p-1.5 text-xs font-bold text-green-600 hover:bg-green-100 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {pendingActionId === finding.id ? "..." : "Accept"}
                    </button>
                    <button
                      onClick={() => onAction(finding.id, "reject")}
                      disabled={pendingActionId === finding.id}
                      title="Reject"
                      className="rounded-md border border-neutral-200 bg-neutral-50 p-1.5 text-xs font-bold text-neutral-500 hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {pendingActionId === finding.id ? "..." : "Reject"}
                    </button>
                    <button
                      onClick={() => {
                        setOverridingId(finding.id);
                        setOverrideDraft(finding.suggestedWording ?? "");
                      }}
                      disabled={pendingActionId === finding.id}
                      title="Override with your own wording"
                      className="rounded-md border border-purple-200 bg-purple-50 p-1.5 text-xs font-bold text-purple-700 hover:bg-purple-100 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Override
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => onAction(finding.id, "revert")}
                    disabled={pendingActionId === finding.id}
                    className="text-xs font-medium text-primary-600 hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {pendingActionId === finding.id ? "..." : "Change"}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}