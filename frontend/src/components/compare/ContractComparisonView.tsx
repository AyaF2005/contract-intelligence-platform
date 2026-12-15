"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeftRight, Loader2, ChevronDown, Sparkles, Download } from "lucide-react";
import Card from "@/components/Card";
import Button from "@/components/Button";
import { get, ApiError } from "@/lib/api-client";
import {
  compareContracts,
  compareVersions,
  downloadComparisonReport,
} from "@/lib/api/comparison";
import { getContractDetail } from "@/lib/api/contracts";
import type {
  ClauseChange,
  ComparedClause,
  ContractComparison,
  ContractVersionSummary,
  TextSegment,
} from "@/types/contract";

interface ContractOption {
  id: string;
  name: string;
}

interface ContractListResponse {
  items: (ContractOption & { status: string })[];
}

/** Two versions of one contract, or two contracts against each other. */
type Mode = "versions" | "contracts";

type ExportState =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string };

type CompareState =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "done"; comparison: ContractComparison; mode: Mode }
  | { kind: "error"; message: string };

const CHANGE_LABELS: Record<ClauseChange, string> = {
  unchanged: "Same",
  changed: "Changed",
  added: "Only in the second",
  removed: "Only in the first",
};

const VERSION_CHANGE_LABELS: Record<ClauseChange, string> = {
  unchanged: "Same",
  changed: "Changed",
  added: "Added",
  removed: "Removed",
};

const CHANGE_STYLES: Record<ClauseChange, string> = {
  unchanged: "bg-neutral-100 text-neutral-600",
  changed: "bg-amber-100 text-amber-700",
  added: "bg-green-100 text-green-700",
  removed: "bg-danger-100 text-danger-700",
};

const SUMMARY_ORDER: ClauseChange[] = ["changed", "added", "removed", "unchanged"];

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    // 409 covers both "still processing" and "no clauses extracted yet", and the
    // API says which, so its wording is better than anything guessed here
    return err.message;
  }
  return "Something went wrong. Please try again.";
}

export function ContractComparisonView({
  initialContractId,
}: {
  initialContractId?: string;
} = {}) {
  const [mode, setMode] = useState<Mode>("versions");
  const [contracts, setContracts] = useState<ContractOption[]>([]);
  const [contractsError, setContractsError] = useState<string | null>(null);
  const [state, setState] = useState<CompareState>({ kind: "idle" });

  const [leftId, setLeftId] = useState("");
  const [rightId, setRightId] = useState("");

  // the contract whose own versions are being compared
  const [subjectId, setSubjectId] = useState(initialContractId ?? "");
  const [versions, setVersions] = useState<ContractVersionSummary[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(false);
  const [leftVersion, setLeftVersion] = useState("");
  const [rightVersion, setRightVersion] = useState("");

  useEffect(() => {
    // only processed contracts have anything extracted to compare
    get<ContractListResponse>("/api/contracts/?status=ready&page_size=100")
      .then((data) => {
        setContracts(data.items);
        if (data.items.length > 0) setLeftId(data.items[0].id);
        if (data.items.length > 1) setRightId(data.items[1].id);
        setSubjectId((chosen) => chosen || (data.items[0]?.id ?? ""));
      })
      .catch((err) => setContractsError(errorMessage(err)));
  }, []);

  // a contract carries its versions in its detail, so there is nothing else to call
  useEffect(() => {
    if (subjectId === "") return;

    let current = true;
    setVersionsLoading(true);
    getContractDetail(subjectId)
      .then((contract) => {
        if (!current) return;
        setVersions(contract.versions);
        // newest first, so this opens on the latest against the one before it
        setRightVersion(contract.versions[0]?.versionId ?? "");
        setLeftVersion(contract.versions[1]?.versionId ?? "");
      })
      .catch(() => {
        if (current) setVersions([]);
      })
      .finally(() => {
        if (current) setVersionsLoading(false);
      });

    return () => {
      current = false;
    };
  }, [subjectId]);

  function runComparison() {
    const asked = mode;
    setState({ kind: "running" });

    const running =
      asked === "versions"
        ? compareVersions(subjectId, leftVersion, rightVersion)
        : compareContracts(leftId, rightId);

    running
      .then((comparison) => setState({ kind: "done", comparison, mode: asked }))
      .catch((err) => setState({ kind: "error", message: errorMessage(err) }));
  }

  function switchMode(next: Mode) {
    setMode(next);
    setState({ kind: "idle" });
  }

  const contractOptions = contracts.map((contract) => ({
    value: contract.id,
    label: contract.name,
  }));

  const samePick =
    mode === "versions"
      ? leftVersion !== "" && leftVersion === rightVersion
      : leftId !== "" && leftId === rightId;

  const canCompare =
    state.kind !== "running" &&
    !samePick &&
    (mode === "versions"
      ? subjectId !== "" && versions.length > 1 && leftVersion !== "" && rightVersion !== ""
      : leftId !== "" && rightId !== "");

  return (
    <div className="flex flex-col gap-6">
      <div
        className="flex gap-1 rounded-xl border border-neutral-200 bg-white p-1"
        role="tablist"
        aria-label="What to compare"
      >
        <ModeTab active={mode === "versions"} onClick={() => switchMode("versions")}>
          Versions of one contract
        </ModeTab>
        <ModeTab active={mode === "contracts"} onClick={() => switchMode("contracts")}>
          Two different contracts
        </ModeTab>
      </div>

      <Card padding="lg">
        {mode === "versions" ? (
          <>
            <div className="grid items-end gap-4 sm:grid-cols-[1fr_1fr_auto]">
              <Picker
                id="compare-subject"
                label="Contract"
                value={subjectId}
                onChange={setSubjectId}
                options={contractOptions}
                emptyLabel="No processed contracts yet"
              />

              <div className="grid grid-cols-2 gap-3">
                <Picker
                  id="compare-left-version"
                  label="From"
                  value={leftVersion}
                  onChange={setLeftVersion}
                  options={versions.map(versionOption)}
                  emptyLabel={versionsLoading ? "Loading…" : "No versions"}
                />
                <Picker
                  id="compare-right-version"
                  label="To"
                  value={rightVersion}
                  onChange={setRightVersion}
                  options={versions.map(versionOption)}
                  emptyLabel={versionsLoading ? "Loading…" : "No versions"}
                />
              </div>

              <Button
                onClick={runComparison}
                disabled={!canCompare}
                isLoading={state.kind === "running"}
              >
                Compare
              </Button>
            </div>

            {samePick && (
              <p className="mt-3 text-sm text-neutral-500">Pick two different versions.</p>
            )}

            {!versionsLoading && subjectId !== "" && versions.length < 2 && (
              <p className="mt-3 text-sm text-neutral-500">
                This contract has only one version. Upload a newer one from its page and the two
                can be compared.
              </p>
            )}
          </>
        ) : (
          <>
            <div className="grid items-end gap-4 sm:grid-cols-[1fr_auto_1fr_auto]">
              <Picker
                id="compare-left"
                label="First contract"
                value={leftId}
                onChange={setLeftId}
                options={contractOptions}
                emptyLabel="No processed contracts yet"
              />
              <ArrowLeftRight
                className="mb-3 hidden h-4 w-4 text-neutral-400 sm:block"
                aria-hidden="true"
              />
              <Picker
                id="compare-right"
                label="Second contract"
                value={rightId}
                onChange={setRightId}
                options={contractOptions}
                emptyLabel="No processed contracts yet"
              />
              <Button
                onClick={runComparison}
                disabled={!canCompare}
                isLoading={state.kind === "running"}
              >
                Compare
              </Button>
            </div>

            {samePick && (
              <p className="mt-3 text-sm text-neutral-500">Pick two different contracts.</p>
            )}

            {!contractsError && contracts.length < 2 && (
              <p className="mt-3 text-sm text-neutral-500">
                Two processed contracts are needed to compare.{" "}
                <Link href="/upload" className="font-medium text-primary-700 hover:underline">
                  Upload another
                </Link>
                .
              </p>
            )}
          </>
        )}

        {contractsError && (
          <p
            role="alert"
            className="mt-3 rounded-lg border border-danger-200 bg-danger-50 px-3 py-2 text-sm text-danger-700"
          >
            {contractsError}
          </p>
        )}
      </Card>

      {state.kind === "running" && (
        <Card padding="lg">
          <div
            className="flex items-center justify-center gap-3 py-6 text-sm text-neutral-500"
            role="status"
            aria-live="polite"
          >
            <Loader2 className="h-5 w-5 animate-spin text-primary-600" aria-hidden="true" />
            Lining up the clauses on both sides…
          </div>
        </Card>
      )}

      {state.kind === "error" && (
        <Card padding="lg">
          <p role="alert" className="text-sm text-danger-700">
            {state.message}
          </p>
        </Card>
      )}

      {state.kind === "done" && <Comparison comparison={state.comparison} mode={state.mode} />}
    </div>
  );
}

function ModeTab({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`flex-1 rounded-lg px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 ${
        active
          ? "bg-accent text-accent-foreground"
          : "text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900"
      }`}
    >
      {children}
    </button>
  );
}

function versionOption(version: ContractVersionSummary) {
  const when = new Date(version.uploadedAt).toLocaleDateString();
  return { value: version.versionId, label: `Version ${version.versionNumber} · ${when}` };
}

function Picker({
  id,
  label,
  value,
  onChange,
  options,
  emptyLabel,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  emptyLabel: string;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-neutral-700">
        {label}
      </label>
      <div className="relative">
        <select
          id={id}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={options.length === 0}
          className="w-full appearance-none rounded-lg border border-neutral-200 bg-white py-2 pl-3 pr-9 text-sm text-neutral-900 disabled:cursor-not-allowed disabled:text-neutral-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
        >
          {options.length === 0 && <option value="">{emptyLabel}</option>}
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown
          className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400"
          aria-hidden="true"
        />
      </div>
    </div>
  );
}

function Comparison({ comparison, mode }: { comparison: ContractComparison; mode: Mode }) {
  const { left, right, summary, changeSummary, clauses } = comparison;
  const [exportState, setExportState] = useState<ExportState>({ kind: "idle" });

  const byVersion = mode === "versions";
  const labels = byVersion ? VERSION_CHANGE_LABELS : CHANGE_LABELS;

  function exportReport() {
    setExportState({ kind: "running" });
    downloadComparisonReport(left.contractId, right.contractId)
      .then(() => setExportState({ kind: "idle" }))
      .catch((err) => setExportState({ kind: "error", message: errorMessage(err) }));
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-neutral-500">
          {clauses.length} clause {clauses.length === 1 ? "type" : "types"} compared
        </p>
        {/* the report is written for two contracts, so it has nothing to say about two versions */}
        {!byVersion && (
          <Button
            size="sm"
            variant="secondary"
            onClick={exportReport}
            isLoading={exportState.kind === "running"}
            disabled={exportState.kind === "running"}
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            Export report
          </Button>
        )}
      </div>

      {exportState.kind === "error" && (
        <p
          role="alert"
          className="rounded-lg border border-danger-200 bg-danger-50 px-3 py-2 text-sm text-danger-700"
        >
          {exportState.message}
        </p>
      )}

      {changeSummary && (
        <Card padding="md">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-primary-700">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            What changed
          </div>
          <p className="text-sm leading-relaxed text-neutral-700">{changeSummary}</p>
        </Card>
      )}

      <Card padding="md">
        <div className="flex flex-wrap gap-8">
          {SUMMARY_ORDER.map((change) => (
            <div key={change} className="flex items-baseline gap-1.5">
              <span className="text-2xl font-bold text-neutral-900">{summary[change] ?? 0}</span>
              <span className="text-sm text-neutral-500">{labels[change].toLowerCase()}</span>
            </div>
          ))}
        </div>
      </Card>

      <div className="grid grid-cols-2 gap-4 px-1 text-sm font-semibold text-neutral-900">
        <div className="truncate" title={left.name}>
          {byVersion ? `Version ${left.versionNumber}` : left.name}
          {!byVersion && (
            <span className="font-normal text-neutral-400"> v{left.versionNumber}</span>
          )}
        </div>
        <div className="truncate" title={right.name}>
          {byVersion ? `Version ${right.versionNumber}` : right.name}
          {!byVersion && (
            <span className="font-normal text-neutral-400"> v{right.versionNumber}</span>
          )}
        </div>
      </div>

      {clauses.length === 0 ? (
        <Card padding="lg">
          <p className="text-center text-sm text-neutral-500">
            {byVersion
              ? "Neither version has any clauses extracted to compare."
              : "Neither contract has any clauses extracted to compare."}
          </p>
        </Card>
      ) : (
        clauses.map((clause, index) => (
          <ClauseRow key={`${clause.label}-${index}`} clause={clause} labels={labels} />
        ))
      )}
    </div>
  );
}

function ClauseRow({
  clause,
  labels,
}: {
  clause: ComparedClause;
  labels: Record<ClauseChange, string>;
}) {
  return (
    <Card padding="none">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 px-4 py-2.5">
        <span className="text-sm font-semibold text-neutral-900">{clause.label}</span>
        <div className="flex items-center gap-2">
          {clause.change === "changed" && (
            <span className="text-xs text-neutral-500">
              {Math.round(clause.similarity * 100)}% of the wording shared
            </span>
          )}
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${CHANGE_STYLES[clause.change]}`}
          >
            {labels[clause.change]}
          </span>
        </div>
      </div>

      <div className="grid gap-px bg-neutral-200 sm:grid-cols-2">
        <ClauseSide text={clause.leftText} segments={clause.leftSegments} />
        <ClauseSide text={clause.rightText} segments={clause.rightSegments} />
      </div>
    </Card>
  );
}

const SEGMENT_STYLES: Record<TextSegment["change"], string> = {
  same: "",
  added: "rounded bg-green-100 px-0.5 text-green-800",
  removed: "rounded bg-danger-100 px-0.5 text-danger-800 line-through",
};

function ClauseSide({ text, segments }: { text: string | null; segments: TextSegment[] }) {
  if (text === null) {
    return (
      <div className="bg-white p-4 text-sm leading-relaxed">
        <span className="italic text-neutral-400">Not in this one</span>
      </div>
    );
  }

  return (
    <div className="bg-white p-4 text-sm leading-relaxed text-neutral-700">
      {segments.length === 0
        ? text
        : segments.map((segment, index) => (
            <span key={index} className={SEGMENT_STYLES[segment.change]}>
              {segment.text}
              {index < segments.length - 1 ? " " : ""}
            </span>
          ))}
    </div>
  );
}
