"use client";
import { useState } from "react";
import type { RiskAuditEntry } from "@/types/contract";
interface RiskAuditTrailProps {
  entries: RiskAuditEntry[];
}

function formatTimestamp(isoString: string): string {
  return new Date(isoString).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const decisionStyles: Record<RiskAuditEntry["decision"], string> = {
  accept: "text-green-700",
  reject: "text-neutral-500",
  override: "text-primary-600",
  revert: "text-neutral-500",
};
const decisionLabels: Record<RiskAuditEntry["decision"], string> = {
  accept: "accepted",
  reject: "rejected",
  override: "overridden",
  revert: "reverted",
};

export function RiskAuditTrail({ entries }: RiskAuditTrailProps) {
  const [isOpen, setIsOpen] = useState(false);
  return (
    <div>
      <button
        onClick={() => setIsOpen((current) => !current)}
        className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-medium text-neutral-700 hover:bg-neutral-50"
      >
        <span>View audit trail</span>
        <span className="text-neutral-400">{isOpen ? "▲" : "▼"}</span>
      </button>
      {isOpen && (
        <div className="border-t border-neutral-200">
          {entries.length === 0 ? (
            <p className="px-4 py-4 text-sm text-neutral-500">
               No decisions have been made on this contract&apos;s risk findings yet.
            </p>
          ) : (
            <ul className="divide-y divide-neutral-100">
              {entries.map((entry) => (
                <li key={`${entry.findingId}-${entry.decidedAt}`} className="px-4 py-3 text-sm">
                  <span className="font-medium text-neutral-900">{entry.findingCategory}</span>
                  <span className="text-neutral-500"> was </span>
                  <span className={`font-medium ${decisionStyles[entry.decision]}`}>
                    {decisionLabels[entry.decision]}
                  </span>
                  <span className="text-neutral-500">
                    {" "}by {entry.decidedBy} · {formatTimestamp(entry.decidedAt)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

