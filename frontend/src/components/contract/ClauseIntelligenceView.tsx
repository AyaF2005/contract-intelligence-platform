"use client";

import { useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { FileText } from "lucide-react";
import Card from "@/components/Card";
import Button from "@/components/Button";
import Spinner from "@/components/Spinner";
import EmptyState from "@/components/EmptyState";
import { ApiError } from "@/lib/api-client";
import { extractClauses } from "@/lib/api/clauses";
import { getDocumentUrl, toAbsoluteUrl } from "@/lib/api/contracts";
import { decideMissingClause, getMissingClauses } from "@/lib/api/missingClauses";
import {
  PROVISIONAL_CONTRACT_TYPES,
  UNCATEGORIZED_LABEL,
  contractTypeLabel,
  type Clause,
  type Contract,
  type ContractType,
  type DecisionType,
  type MissingClauseFinding,
  type MissingClauseResult,
} from "@/types/contract";

interface ClauseIntelligenceViewProps {
  contract: Contract;
  initialClauses: Clause[];
  initialExtractionRan: boolean;
  initialMissing: MissingClauseResult;
}

type ExtractionState =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string };

interface ClauseGroup {
  category: string;
  clauses: Clause[];
}

// a clause shorter than this reads fine at a glance, so it is never collapsed
const PREVIEW_THRESHOLD = 240;

function errorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 409) {
    return "This contract hasn't finished processing yet.";
  }
  if (err instanceof ApiError && err.status === 502) {
    return "Clause extraction failed. Please try again.";
  }
  if (err instanceof ApiError) {
    return err.message;
  }
  return "Something went wrong. Please try again.";
}

// One group per category, in first-seen order, with Uncategorized always last.
function groupByCategory(clauses: Clause[]): ClauseGroup[] {
  const order: string[] = [];
  const byCategory: Record<string, Clause[]> = {};
  for (const clause of clauses) {
    const key = clause.category ?? UNCATEGORIZED_LABEL;
    if (!byCategory[key]) {
      byCategory[key] = [];
      order.push(key);
    }
    byCategory[key].push(clause);
  }
  return order
    .map((category) => ({ category, clauses: byCategory[category] }))
    .sort((a, b) => {
      if (a.category === UNCATEGORIZED_LABEL) return 1;
      if (b.category === UNCATEGORIZED_LABEL) return -1;
      return 0;
    });
}

export function ClauseIntelligenceView({
  contract,
  initialClauses,
  initialExtractionRan,
  initialMissing,
}: ClauseIntelligenceViewProps) {
  const [clauses, setClauses] = useState<Clause[]>(initialClauses);
  const [hasExtracted, setHasExtracted] = useState(initialExtractionRan);
  const [missing, setMissing] = useState<MissingClauseResult>(initialMissing);
  const [state, setState] = useState<ExtractionState>({ kind: "idle" });
  const [activeCategory, setActiveCategory] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());

  // One reused browser tab for the contract PDF. Held as a handle (survives
  // across clicks) and also given a stable window name, so clicking another
  // "View page" re-points the same tab instead of stacking new ones. NB: never
  // null this tab's `opener` -- that also severs name-based reuse.
  const pdfWindowRef = useRef<Window | null>(null);

  const isReady = contract.processingStatus === "done";

  // Open the original PDF on `pageNumber` (via the PDF `#page=` fragment) in
  // that one tab. The window is grabbed synchronously so the click still counts
  // as a user gesture (not pop-up blocked); the signed URL is fetched
  // afterwards -- a fresh 10-minute URL each click, never stale.
  async function openPdfAtPage(pageNumber: number) {
    let tab = pdfWindowRef.current;
    if (!tab || tab.closed) {
      tab = window.open("", "contract-pdf-viewer");
      pdfWindowRef.current = tab;
    }
    try {
      const { url } = await getDocumentUrl(contract.id);
      const base = toAbsoluteUrl(url);
      // A stable local URL would change only by #fragment between clicks, which
      // some PDF viewers ignore; a cache-bust forces a real navigation. Azure
      // already returns a fresh signed URL each call (and a param would break
      // its signature), so only touch unsigned URLs.
      const bust = base.includes("?") ? "" : `?t=${Date.now()}`;
      const target = `${base}${bust}#page=${pageNumber}`;
      if (tab) {
        tab.location.replace(target);
        tab.focus();
      } else {
        window.location.assign(target);
      }
    } catch {
      tab?.close();
      if (pdfWindowRef.current === tab) pdfWindowRef.current = null;
    }
  }

  const groups = useMemo(() => groupByCategory(clauses), [clauses]);
  const visibleGroups = activeCategory
    ? groups.filter((group) => group.category === activeCategory)
    : groups;

  const namedCategoryCount = groups.filter(
    (group) => group.category !== UNCATEGORIZED_LABEL,
  ).length;
  const visibleCount = visibleGroups.reduce(
    (sum, group) => sum + group.clauses.length,
    0,
  );

  function toggle(key: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }

  function runExtraction() {
    setState({ kind: "running" });
    extractClauses(contract.id)
      .then((result) => {
        setClauses(result.clauses);
        setHasExtracted(true);
        setActiveCategory(null);
        setExpanded(new Set());
        setState({ kind: "idle" });
        // the same run recomputes missing-clause findings; refresh them so the
        // section stays in step. A refresh failure must not undo the re-run.
        getMissingClauses(contract.id)
          .then(setMissing)
          .catch(() => {});
      })
      .catch((err) => {
        setState({ kind: "error", message: errorMessage(err) });
      });
  }

  const hasClauses = hasExtracted && clauses.length > 0;

  let content: ReactNode;

  if (state.kind === "running") {
    content = (
      <div
        className="flex items-center justify-center gap-3 p-12 text-sm text-neutral-500"
        role="status"
        aria-live="polite"
      >
        <Spinner />
        Analyzing contract clauses…
      </div>
    );
  } else if (hasClauses) {
    content = (
      <div>
        {state.kind === "error" && (
          <p
            role="alert"
            className="border-b border-danger-200 bg-danger-50 px-6 py-3 text-sm text-danger-700"
          >
            {state.message}
          </p>
        )}

        <div className="flex items-center justify-between gap-3 border-b border-neutral-200 px-6 py-3">
          {activeCategory ? (
            <p className="text-sm text-neutral-500">
              {visibleCount} {activeCategory} {visibleCount === 1 ? "clause" : "clauses"}
            </p>
          ) : (
            <span />
          )}
          <Button variant="secondary" size="sm" onClick={runExtraction}>
            Re-run extraction
          </Button>
        </div>

        <div>
          {visibleGroups.map((group, groupIndex) => (
            <section
              key={group.category}
              aria-label={`${group.category} clauses`}
              className={groupIndex > 0 ? "mt-8" : ""}
            >
              <div className="flex items-center gap-2 border-b border-neutral-200 bg-neutral-50 px-6 py-2.5">
                <h2 className="text-sm font-semibold text-neutral-800">
                  {group.category}
                </h2>
                <span className="rounded-full bg-neutral-200 px-2 text-xs font-medium tabular-nums text-neutral-600">
                  {group.clauses.length}
                </span>
              </div>
              <ul className="space-y-2 bg-neutral-50/50 p-3">
                {group.clauses.map((clause, index) => {
                  const key = `${group.category}::${index}`;
                  const isOpen = expanded.has(key);
                  const isLong = clause.text.trim().length > PREVIEW_THRESHOLD;
                  return (
                    <li
                      key={key}
                      className="rounded-lg border-l-4 border-l-primary-400 bg-white px-5 py-4 shadow-sm"
                    >
                      <div className="flex items-center gap-2">
                        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-primary-100 text-[10px] font-bold text-primary-700">
                          {index + 1}
                        </span>
                        <span className="inline-block rounded-full border border-neutral-200 bg-white px-2.5 py-0.5 text-xs font-medium text-neutral-600">
                          {clause.rawType}
                        </span>
                        {clause.pageNumber != null && (
                          <button
                            type="button"
                            onClick={() => openPdfAtPage(clause.pageNumber!)}
                            className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs font-medium text-primary-700 hover:underline"
                            title={`Open the original PDF at page ${clause.pageNumber} in a new tab`}
                          >
                            <FileText className="h-3 w-3" aria-hidden="true" />
                            View page {clause.pageNumber}
                          </button>
                        )}
                      </div>
                      <p
                        className={`mt-2 whitespace-pre-wrap text-sm leading-relaxed text-neutral-700 ${
                          isOpen || !isLong ? "" : "line-clamp-3"
                        }`}
                      >
                        {clause.text}
                      </p>
                      {isLong && (
                        <button
                          type="button"
                          onClick={() => toggle(key)}
                          aria-expanded={isOpen}
                          className="mt-1.5 text-xs font-medium text-primary-700 hover:underline"
                        >
                          {isOpen ? "Show less" : "Show full clause"}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      </div>
    );
  } else {
    const title = hasExtracted
      ? "No standard clauses were identified"
      : "Clauses haven't been extracted yet";
    const description = hasExtracted
      ? "The analysis ran but didn't find any standard clauses in this contract."
      : isReady
        ? "Run clause extraction to pull the standard clauses out of this contract."
        : "This contract is still being processed. Clause extraction will be available once it's ready.";

    content = (
      <div>
        <EmptyState
          icon={<FileText className="h-8 w-8" aria-hidden="true" />}
          title={title}
          description={description}
          actionLabel={
            isReady
              ? hasExtracted
                ? "Run extraction again"
                : "Extract Clauses"
              : undefined
          }
          onAction={isReady ? runExtraction : undefined}
        />
        {state.kind === "error" && (
          <p className="pb-8 text-center text-sm text-danger-700">
            {state.message}
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="p-6">
      <Link
        href={`/contracts/${contract.id}`}
        className="text-sm text-neutral-500 hover:underline"
      >
        ← Back to {contract.name}
      </Link>
      <h1 className="mt-2 text-3xl font-bold tracking-tight text-neutral-900">Clause Intelligence</h1>
      <p className="mt-1 text-sm text-neutral-500">{contract.fileName}</p>

      {hasClauses && (
        <>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
            <KpiTile value={clauses.length} label="Clauses Found" />
            <KpiTile value={namedCategoryCount} label="Categories" />
            <KpiTile value={missing.findings.length} label="Missing Clauses" />
          </div>

          <CategoryFilter
            groups={groups}
            total={clauses.length}
            active={activeCategory}
            onChange={setActiveCategory}
          />
        </>
      )}

      <Card className="mt-4" padding="none">
        {content}
      </Card>

      <MissingClausesSection
        contractId={contract.id}
        missing={missing}
        onDecided={setMissing}
      />
    </div>
  );
}

// Shows clauses the system expected for this contract type but did not
// detect -- kept visually apart from the extracted clauses above so the two
// are never confused. Each finding carries Accept / Reject / Override actions
// (Story 204); decisions are applied through the backend and this section
// always re-reads the merged result afterwards rather than guessing the new
// state locally.
function MissingClausesSection({
  contractId,
  missing,
  onDecided,
}: {
  contractId: string;
  missing: MissingClauseResult;
  onDecided: (result: MissingClauseResult) => void;
}) {
  const { analysisState, contractType, findings } = missing;

  if (analysisState === "not_run") {
    return (
      <MissingClausesCard>
        <p className="mt-1 text-sm text-neutral-500">
          Missing-clause analysis has not run yet.
        </p>
      </MissingClausesCard>
    );
  }

  if (analysisState === "categorization_unavailable") {
    return (
      <MissingClausesCard>
        <p className="mt-1 text-sm text-neutral-700">
          Missing-clause analysis is unavailable for this version.
        </p>
        <p className="mt-1 text-sm text-neutral-500">
          Clause categorization could not be completed, so expected-clause checks
          were skipped. Re-run extraction to try again.
        </p>
      </MissingClausesCard>
    );
  }

  if (contractType === null || contractType === "other") {
    return (
      <MissingClausesCard>
        <p className="mt-1 text-sm text-neutral-500">
          No expected-clause profile is available for this contract type, so
          missing clauses can&rsquo;t be identified.
        </p>
      </MissingClausesCard>
    );
  }

  if (findings.length === 0) {
    return (
      <MissingClausesCard>
        <p className="mt-1 text-sm text-neutral-700">
          No expected clauses appear to be missing.
        </p>
        <ProfileNote contractType={contractType} />
      </MissingClausesCard>
    );
  }

  return (
    <Card className="mt-4" padding="none">
      <div className="border-b border-neutral-200 px-6 py-3">
        <h2 className="text-sm font-semibold text-neutral-800">
          Missing clauses ({findings.length})
        </h2>
        <p className="mt-0.5 text-xs text-neutral-500">
          Expected for {contractTypeLabel(contractType)} contracts but not
          detected in this document.
        </p>
      </div>
      <ul className="divide-y divide-neutral-100">
        {findings.map((finding) => (
          <MissingClauseFindingRow
            key={finding.id}
            contractId={contractId}
            finding={finding}
            onDecided={onDecided}
          />
        ))}
      </ul>
      <div className="px-6 pb-4">
        <ProfileNote contractType={contractType} />
      </div>
    </Card>
  );
}

type FindingStage = "actions" | "override" | "summary";

function initialStage(finding: MissingClauseFinding): FindingStage {
  return finding.status === "open" ? "actions" : "summary";
}

const statusLabels: Record<MissingClauseFinding["status"], string> = {
  open: "Open",
  accepted: "Accepted",
  rejected: "Rejected",
  overridden: "Overridden",
};

const statusStyles: Record<MissingClauseFinding["status"], string> = {
  open: "bg-neutral-100 text-neutral-600",
  accepted: "bg-green-50 text-green-700",
  rejected: "bg-neutral-100 text-neutral-600",
  overridden: "bg-purple-50 text-purple-700",
};

const decisionPastTense: Record<DecisionType, string> = {
  accept: "Accepted",
  reject: "Rejected",
  override: "Overridden",
};

function formatDecisionTimestamp(isoString: string): string {
  return new Date(isoString).toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// One missing-clause finding, with its own Accept / Reject / Override
// actions, current-status display and decision-history disclosure (Story
// 204). A category that's no longer detected at all (stillMissing === false)
// never offers actions again -- that state can't be "fixed" by deciding
// again the way a contract-type-change re-review can, so re-showing buttons
// there would promise something the backend can't deliver.
function MissingClauseFindingRow({
  contractId,
  finding,
  onDecided,
}: {
  contractId: string;
  finding: MissingClauseFinding;
  onDecided: (result: MissingClauseResult) => void;
}) {
  const [stage, setStage] = useState<FindingStage>(() => initialStage(finding));
  const [overrideValue, setOverrideValue] = useState(finding.overrideValue ?? "");
  const [justification, setJustification] = useState(finding.justification ?? "");
  const [pending, setPending] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);

  const canActAgain = finding.stillMissing;

  function decide(decision: DecisionType, overrideText?: string, justificationText?: string) {
    setPending(true);
    setActionError(null);
    decideMissingClause(contractId, finding.category, {
      decision,
      overrideValue: overrideText,
      justification: justificationText,
    })
      .then(() => getMissingClauses(contractId))
      .then((result) => {
        onDecided(result);
        setStage("summary");
      })
      .catch((err) => setActionError(errorMessage(err)))
      .finally(() => setPending(false));
  }

  return (
    <li className="px-6 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="inline-block rounded-full border border-warning-200 bg-warning-50 px-2.5 py-0.5 text-xs font-medium text-warning-800">
            {finding.category}
          </span>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-neutral-700">
            {finding.explanation}
          </p>
        </div>
        {finding.status !== "open" && (
          <span
            className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${statusStyles[finding.status]}`}
          >
            {statusLabels[finding.status]}
          </span>
        )}
      </div>

      {finding.needsReReview && (
        <p className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">
          ⚠ Re-review needed — {finding.reReviewReason}
        </p>
      )}

      {actionError && (
        <p role="alert" className="mt-2 text-xs text-danger-700">
          {actionError}
        </p>
      )}

      {stage === "actions" && (
        <div className="mt-3 flex gap-1.5">
          <Button
            variant="secondary"
            size="sm"
            disabled={pending}
            onClick={() => decide("accept")}
          >
            Accept
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={pending}
            onClick={() => decide("reject")}
          >
            Reject
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={pending}
            onClick={() => setStage("override")}
          >
            Override
          </Button>
        </div>
      )}

      {stage === "override" && (
        <div className="mt-3 flex max-w-md flex-col gap-2">
          <label className="text-xs font-medium text-neutral-700">
            Override value
            <textarea
              value={overrideValue}
              onChange={(e) => setOverrideValue(e.target.value)}
              placeholder="What should this clause say?"
              className="mt-1 w-full rounded-md border border-neutral-200 p-2 text-xs"
              rows={2}
            />
          </label>
          <label className="text-xs font-medium text-neutral-700">
            Justification
            <textarea
              value={justification}
              onChange={(e) => setJustification(e.target.value)}
              placeholder="Why doesn't the AI finding apply here?"
              className="mt-1 w-full rounded-md border border-neutral-200 p-2 text-xs"
              rows={2}
            />
          </label>
          <div className="flex gap-1.5">
            <Button
              variant="primary"
              size="sm"
              disabled={pending || !overrideValue.trim() || !justification.trim()}
              onClick={() => decide("override", overrideValue.trim(), justification.trim())}
            >
              Save
            </Button>
            <Button variant="secondary" size="sm" disabled={pending} onClick={() => setStage("actions")}>
              Cancel
            </Button>
          </div>
        </div>
      )}

      {stage === "summary" && (
        <div className="mt-2 text-xs text-neutral-500">
          {finding.decidedBy && finding.decidedAt && (
            <p>
              By {finding.decidedBy} · {formatDecisionTimestamp(finding.decidedAt)}
            </p>
          )}
          {finding.status === "overridden" && (
            <div className="mt-1.5 max-w-md rounded-md bg-neutral-50 p-2 text-neutral-700">
              <p>
                <span className="font-medium text-neutral-500">Override: </span>
                {finding.overrideValue}
              </p>
              {finding.justification && (
                <p className="mt-1">
                  <span className="font-medium text-neutral-500">Reason: </span>
                  {finding.justification}
                </p>
              )}
            </div>
          )}
          <div className="mt-2 flex items-center gap-3">
            {canActAgain && (
              <button
                type="button"
                onClick={() => setStage("actions")}
                className="font-medium text-primary-600 hover:underline"
              >
                Change decision
              </button>
            )}
            {finding.decisions.length > 0 && (
              <button
                type="button"
                onClick={() => setHistoryOpen((open) => !open)}
                className="font-medium text-neutral-500 hover:underline"
              >
                {historyOpen ? "Hide" : "View"} decision history ({finding.decisions.length})
              </button>
            )}
          </div>
          {historyOpen && (
            <ul className="mt-2 max-w-md divide-y divide-neutral-100 rounded-md border border-neutral-100">
              {[...finding.decisions].reverse().map((entry, index) => (
                <li key={index} className="px-3 py-2">
                  <p>
                    <span className="font-medium text-neutral-700">
                      {decisionPastTense[entry.decision]}
                    </span>{" "}
                    by {entry.decidedBy} · {formatDecisionTimestamp(entry.decidedAt)}
                  </p>
                  {entry.overrideValue && (
                    <p className="mt-1 text-neutral-600">Override: {entry.overrideValue}</p>
                  )}
                  {entry.justification && (
                    <p className="mt-0.5 text-neutral-600">Reason: {entry.justification}</p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </li>
  );
}

function MissingClausesCard({ children }: { children: ReactNode }) {
  return (
    <Card className="mt-4" padding="md">
      <h2 className="text-sm font-semibold text-neutral-800">Missing Clauses</h2>
      {children}
    </Card>
  );
}

function ProfileNote({ contractType }: { contractType: ContractType }) {
  if (!PROVISIONAL_CONTRACT_TYPES.has(contractType)) return null;
  return (
    <p className="mt-3 text-xs text-neutral-400">
      The expected-clause profile for {contractTypeLabel(contractType)}{" "}
      contracts is provisional and may be refined.
    </p>
  );
}

function KpiTile({ value, label }: { value: number; label: string }) {
  return (
    <div className="rounded-lg border border-neutral-200 bg-white p-4 shadow-sm">
      <p className="text-2xl font-bold text-neutral-900">{value}</p>
      <p className="mt-0.5 text-xs text-neutral-500">{label}</p>
    </div>
  );
}


function CategoryFilter({
  groups,
  total,
  active,
  onChange,
}: {
  groups: ClauseGroup[];
  total: number;
  active: string | null;
  onChange: (category: string | null) => void;
}) {
  if (groups.length < 2) return null;

  const chip = (label: string, count: number, value: string | null) => {
    const isActive = active === value;
    return (
      <button
        key={label}
        type="button"
        aria-pressed={isActive}
        onClick={() => onChange(value)}
        className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
          isActive
            ? "border-primary-300 bg-primary-50 text-primary-700"
            : "border-neutral-200 bg-white text-neutral-600 hover:bg-neutral-50"
        }`}
      >
        {label}
        <span
          className={`tabular-nums ${isActive ? "text-primary-500" : "text-neutral-400"}`}
        >
          {count}
        </span>
      </button>
    );
  };

  return (
    <Card className="mt-4" padding="sm">
      <div className="flex flex-wrap gap-x-3 gap-y-2">
        {chip("All", total, null)}
        {groups.map((group) =>
          chip(group.category, group.clauses.length, group.category),
        )}
      </div>
    </Card>
  );
}
