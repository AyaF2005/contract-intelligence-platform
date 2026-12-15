"use client";
import { useState } from "react";
import Link from "next/link";
import type { RiskFinding, RiskDecisionType } from "@/types/contract";

interface RiskDetailsDrawerProps {
  finding: RiskFinding | null;
  contractId: string;
  onClose: () => void;
  onAction: (
    findingId: string,
    decision: RiskDecisionType,
    replacementWording?: string | null
  ) => void;
  pendingActionId: string | null;
}

const severityLabels: Record<string, string> = {
  high: "🔴 High",
  medium: "🟠 Medium",
  low: "🟢 Low",
};

const businessImpactLabels: Record<string, string> = {
  financial: "Financial",
  operational: "Operational",
  compliance: "Compliance",
};

const statusStyles: Record<string, string> = {
  open: "bg-primary-50 text-primary-700",
  accepted: "bg-green-50 text-green-700",
  overridden: "bg-purple-50 text-purple-700",
  rejected: "bg-neutral-100 text-neutral-600",
};

const decisionLabels: Record<RiskDecisionType, string> = {
  accept: "accepted",
  reject: "rejected",
  override: "overridden",
  revert: "reverted to open",
};

const TRUNCATE_LENGTH = 160;

function ExpandableText({ text }: { text: string }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const needsTruncation = text.length > TRUNCATE_LENGTH;

  if (!needsTruncation) {
    return <p className="mt-1 text-sm text-neutral-700">{text}</p>;
  }

  return (
    <div className="mt-1">
      <p className="text-sm text-neutral-700">
        {isExpanded ? text : `${text.slice(0, TRUNCATE_LENGTH)}...`}
      </p>
      <button
        onClick={() => setIsExpanded((prev) => !prev)}
        className="mt-1 text-xs font-medium text-primary-600 hover:underline"
      >
        {isExpanded ? "Read less" : "Read more"}
      </button>
    </div>
  );
}

export function RiskDetailsDrawer({ finding, contractId, onClose, onAction, pendingActionId }: RiskDetailsDrawerProps) {
  const [overrideDraft, setOverrideDraft] = useState("");
  const [isOverriding, setIsOverriding] = useState(false);

  if (!finding) return null;

  const isPending = pendingActionId === finding.id;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div
        className="h-full w-full max-w-md overflow-y-auto bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-neutral-200 px-5 py-4">
          <h2 className="text-sm font-semibold text-neutral-900">Risk Details</h2>
          <button onClick={onClose} className="text-neutral-400 hover:text-neutral-600">
            ✕
          </button>
        </div>

        <div className="space-y-5 px-5 py-5">
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Risk</p>
            <p className="mt-1 text-sm font-medium text-neutral-900">{finding.category}</p>
          </div>

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Severity</p>
            <p className="mt-1 text-sm text-neutral-900">{severityLabels[finding.severity]}</p>
          </div>

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Business Impact</p>
            <p className="mt-1 text-sm text-neutral-900">{businessImpactLabels[finding.businessImpact]}</p>
          </div>

          {finding.pageNumber !== null && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Source</p>
              <p className="mt-1 text-sm text-neutral-900">Page {finding.pageNumber}</p>
              <Link
                href={`/contracts/${contractId}?page=${finding.pageNumber}${
                  finding.evidence ? `&highlight=${encodeURIComponent(finding.evidence)}` : ""
                }`}
                className="mt-1 inline-block text-xs font-medium text-primary-600 hover:underline"
              >
                ↗ Open Source Location
              </Link>
            </div>
          )}

          {finding.evidence && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Contract Text</p>
              <p className="mt-1 text-sm italic text-neutral-600">&ldquo;{finding.evidence}&rdquo;</p>
            </div>
          )}

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Why This Matters</p>
            <ExpandableText text={finding.explanation} />
          </div>

          {finding.suggestedWording && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Recommendation</p>
              <ExpandableText text={finding.suggestedWording} />
            </div>
          )}

          {finding.status === "overridden" && finding.replacementWording && (
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Replacement Wording</p>
              <p className="mt-1 text-sm text-primary-600">{finding.replacementWording}</p>
            </div>
          )}

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Decision</p>
            <span
              className={`mt-1 inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${statusStyles[finding.status]}`}
            >
              {finding.status === "open" ? "Open" : finding.status}
            </span>
          </div>

          {isOverriding ? (
            <div className="flex flex-col gap-2">
              <textarea
                value={overrideDraft}
                onChange={(e) => setOverrideDraft(e.target.value)}
                placeholder="Enter replacement wording..."
                className="w-full rounded-md border border-neutral-200 p-2 text-sm"
                rows={3}
              />
              <div className="flex gap-2">
                <button
                  onClick={() => {
                    onAction(finding.id, "override", overrideDraft);
                    setIsOverriding(false);
                    setOverrideDraft("");
                  }}
                  disabled={isPending}
                  className="rounded-md bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-700 disabled:opacity-50"
                >
                  Save
                </button>
                <button
                  onClick={() => setIsOverriding(false)}
                  className="rounded-md border border-neutral-200 px-3 py-1.5 text-xs text-neutral-600 hover:bg-neutral-50"
                >
                  Cancel
                </button>
              </div>
            </div>
          ) : finding.status === "open" ? (
            <div className="flex gap-2">
              <button
                onClick={() => onAction(finding.id, "accept")}
                disabled={isPending}
                className="rounded-md border border-green-200 bg-green-50 px-3 py-1.5 text-xs font-bold text-green-600 hover:bg-green-100 disabled:opacity-50"
              >
                Accept
              </button>
              <button
                onClick={() => onAction(finding.id, "reject")}
                disabled={isPending}
                className="rounded-md border border-neutral-200 bg-neutral-50 px-3 py-1.5 text-xs font-bold text-neutral-500 hover:bg-neutral-100 disabled:opacity-50"
              >
                Reject
              </button>
              <button
                onClick={() => {
                  setIsOverriding(true);
                  setOverrideDraft(finding.suggestedWording ?? "");
                }}
                disabled={isPending}
                className="rounded-md border border-purple-200 bg-purple-50 px-3 py-1.5 text-xs font-bold text-purple-700 hover:bg-purple-100 disabled:opacity-50"
              >
                Override
              </button>
            </div>
          ) : (
            <button
              onClick={() => onAction(finding.id, "revert")}
              disabled={isPending}
              className="text-sm font-medium text-primary-600 hover:underline disabled:opacity-50"
            >
              Change decision
            </button>
          )}

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">History</p>
            {finding.decisions.length === 0 ? (
              <p className="mt-1 text-sm text-neutral-500">No decisions recorded yet.</p>
            ) : (
              <ul className="mt-1 space-y-1">
                {finding.decisions.map((d, i) => (
                  <li key={i} className="text-sm text-neutral-600">
                    {new Date(d.decidedAt).toLocaleString("en-US", {
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}{" "}
                    · {decisionLabels[d.decision]} by {d.decidedBy}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

