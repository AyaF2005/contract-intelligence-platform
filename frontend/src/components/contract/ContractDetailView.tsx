"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import Card from "@/components/Card";
import Modal from "@/components/Modal";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle,
  FileText,
  HeartPulse,
  MoreHorizontal,
  Sparkles,
  Trash2,
  type LucideIcon,
} from "lucide-react";

import {
  DocumentViewer,
  type JumpRequest,
  type HighlightedFinding,
} from "@/components/contract/DocumentViewer";
import {
  deleteContract,
  getDocumentUrl,
  getContractIntelligenceSummaries,
  toAbsoluteUrl,
} from "@/lib/api/contracts";
import { getRiskFindings } from "@/lib/api/risks";
import { getApprovalReview } from "@/lib/api/approval-review";
import { VersionHistory } from "@/components/contract/VersionHistory";
import { SimilarContractNotice } from "@/components/contract/similar-contract-notice";
import { ContractTypeEditor } from "@/components/contract/ContractTypeEditor";
import type {
  Contract,
  ClauseExtractionResult,
  RiskFinding,
  ContractIntelligenceSummary,
  ApprovalReview,
} from "@/types/contract";
import type { ContractDateItem } from "@/types/deadline";

interface ContractDetailViewProps {
  contract: Contract;
  clauses: ClauseExtractionResult;
  dates: ContractDateItem[];
  initialPage?: number;
  initialHighlight?: string;
  // set when a superseded version is being read rather than the current one
  versionId?: string;
}

function formatDate(
  dateString: string
): string {
  return new Date(
    dateString
  ).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function ContractDetailView({
  contract,
  clauses,
  dates,
  initialPage,
  initialHighlight,
  versionId,
}: ContractDetailViewProps) {
  const shownVersion =
    versionId === undefined
      ? null
      : (contract.versions.find((v) => v.versionId === versionId) ?? null);
  const readingOld =
    shownVersion !== null && shownVersion.versionNumber !== contract.versionNumber;
  const router = useRouter();

  const hasFailed =
    contract.processingStatus === "failed";
  const isReady =
    contract.status === "ready";
  const [
    documentUrl,
    setDocumentUrl,
  ] = useState<string | null>(null);
  const [showFindingsOverlay, setShowFindingsOverlay] = useState(false);
  const [allFindings, setAllFindings] = useState<RiskFinding[] | null>(null);
  const [selectedFinding, setSelectedFinding] = useState<RiskFinding | null>(null);

  async function toggleFindingsOverlay() {
    const next = !showFindingsOverlay;
    setShowFindingsOverlay(next);
    if (next && allFindings === null) {
      try {
        const findings = await getRiskFindings(contract.id);
        setAllFindings(findings);
      } catch {
        setAllFindings([]);
      }
    }
  }

  const highlightedFindings: HighlightedFinding[] =
    showFindingsOverlay && allFindings
      ? allFindings
          .filter((f) => f.evidence !== null && f.pageNumber !== null)
          .map((f) => ({
            id: f.id,
            evidence: f.evidence as string,
            severity: f.severity,
            pageNumber: f.pageNumber,
          }))
      : [];
  const [
    jumpRequest,
  ] = useState<JumpRequest | null>(
    initialPage ? { page: initialPage, nonce: 0 } : null
  );

  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [isMenuOpen, setIsMenuOpen] = useState(false);

  // Real health score, risk level, and approval status for the KPI
  // snapshot and analysis card previews - the same lightweight data
  // already used on the Contracts list, just for this one contract.
  const [intelligence, setIntelligence] = useState<ContractIntelligenceSummary | null>(null);
  const [approval, setApproval] = useState<ApprovalReview | null>(null);

  const [openFindings, setOpenFindings] = useState<RiskFinding[] | null>(null);

  useEffect(() => {
    if (!isReady) return;
    getContractIntelligenceSummaries([contract.id])
      .then((byId) => setIntelligence(byId[contract.id] ?? null))
      .catch(() => {});
    getApprovalReview(contract.id)
      .then(setApproval)
      .catch(() => {});
    getRiskFindings(contract.id)
      .then((findings) => setOpenFindings(findings.filter((f) => f.status === "open")))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contract.id, isReady]);

  async function handleDeleteContract() {
    setIsDeleting(true);
    setDeleteError(null);

    try {
      await deleteContract(contract.id);
      router.push("/contracts");
      router.refresh();
    } catch (error) {
      setDeleteError(
        error instanceof Error
          ? error.message
          : "Failed to delete contract."
      );
      setIsDeleting(false);
    }
  }
  function healthRatingLabel(score: number): string {
    if (score >= 85) return "Excellent";
    if (score >= 70) return "Good";
    if (score >= 50) return "Concerning";
    return "Critical";
  }

  const severityCounts = { high: 0, medium: 0, low: 0 };
  if (openFindings) {
    for (const f of openFindings) severityCounts[f.severity]++;
  }
  const severityParts = (["high", "medium", "low"] as const)
    .filter((s) => severityCounts[s] > 0)
    .map((s) => `${severityCounts[s]} ${s.charAt(0).toUpperCase() + s.slice(1)}`);

  const severityRank = { high: 2, medium: 1, low: 0 };
  const topRisk = openFindings?.length
    ? openFindings.reduce((worst, f) => (severityRank[f.severity] > severityRank[worst.severity] ? f : worst))
    : null;

  const healthTone: "success" | "primary" | "danger" | "neutral" =
    intelligence?.healthScore == null
      ? "neutral"
      : intelligence.healthScore >= 70
        ? "success"
        : intelligence.healthScore >= 50
          ? "primary"
          : "danger";

  const intelligenceCards = [
    {
      title: "Clause Intelligence",
      icon: FileText,
      tone: "primary" as const,
      description:
        clauses.extractionRan && clauses.clauses.length > 0
          ? `${clauses.clauses.length} Clauses Detected`
          : clauses.extractionRan
            ? "No standard clauses identified yet"
            : "Extraction pending",
      href: `/contracts/${contract.id}/clauses`,
      active: true,
    },
    {
      title: "Risk Detection",
      icon: AlertTriangle,
      tone: (openFindings && openFindings.length > 0 ? "danger" : "success") as "danger" | "success",
      description: openFindings
        ? openFindings.length > 0
          ? `${openFindings.length} Risk${openFindings.length === 1 ? "" : "s"} Found (${severityParts.join(" · ")})`
          : "No Risks Found"
        : "Analyzing...",
      highlight: topRisk ? `Top Risk: ${topRisk.category}` : undefined,
      href: `/contracts/${contract.id}/risks`,
      active: true,
    },
    {
      title: "Health Score",
      icon: HeartPulse,
      tone: healthTone,
      description: intelligence?.healthScore != null
        ? `${intelligence.healthScore}/100`
        : "Not yet calculated",
      highlight: intelligence?.healthScore != null
        ? `${healthRatingLabel(intelligence.healthScore)} Health`
        : undefined,
      href: `/contracts/${contract.id}/health`,
      active: isReady,
    },
    {
      title: "AI Summary",
      icon: Sparkles,
      tone: "neutral" as const,
      description: isReady ? "Summary Generated" : "Not yet generated",
      href: `/contracts/${contract.id}/summary`,
      active: isReady,
    },
    {
      title: "Approval Review",
      icon: CheckCircle,
      tone: "primary" as const,
      description: approval
        ? approval.blockingIssues.length > 0
          ? `${approval.blockingIssues.length} Blocking Issue${approval.blockingIssues.length === 1 ? "" : "s"}`
          : "No Blocking Issues"
        : "Not yet available",
      href: `/contracts/${contract.id}/approval-review`,
      active: true,
    },
  ];

  return (
    <div className="p-6">
      <Link
        href="/contracts"
        className="text-sm text-neutral-500 hover:underline"
      >
        ← Back to contracts
      </Link>

      {readingOld && shownVersion && (
        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-warning-200 bg-warning-50 px-3 py-2 text-sm text-warning-800">
          <span>
            Reading <span className="font-semibold">version {shownVersion.versionNumber}</span> of{" "}
            {contract.versions.length}. Version {contract.versionNumber} is current.
          </span>
          <Link
            href={`/contracts/${contract.id}`}
            className="font-medium underline underline-offset-2"
          >
            Back to current
          </Link>
        </div>
      )}

      <SimilarContractNotice
        contractId={contract.id}
        versionCount={contract.versions.length}
      />

      <div className="mt-3 flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <h1 className="text-3xl font-bold tracking-tight text-neutral-900">{contract.name}</h1>
          <div className="mt-2">
            <ContractTypeEditor
              contractId={contract.id}
              contractType={contract.contractType}
              contractTypeSource={contract.contractTypeSource}
            />
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm text-neutral-500">
            <StatusBadge
              status={contract.status}
              hasFailed={hasFailed}
            />
            <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-xs font-medium text-neutral-600">
              Version {contract.versionNumber}
            </span>
            <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-xs font-medium text-neutral-600">
              {contract.pageCount ?? "—"} Pages
            </span>
            <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-xs font-medium text-neutral-600">
              Uploaded {formatDate(contract.uploadDate)}
            </span>
            <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-xs font-medium text-neutral-600">
              By {contract.uploadedBy}
            </span>
          </div>
        </div>

        {isReady && (
          <div className="shrink-0 lg:w-[420px]">
            <div className="grid grid-cols-2 gap-2">
              <KpiTile label="Health Score" value={intelligence?.healthScore ?? "—"} />
              <KpiTile label="Risk Signals" value={openFindings?.length ?? "—"} />
              <KpiTile label="Clauses" value={clauses.clauses.length} />
              <KpiTile
                label="Blocking Issues"
                value={approval?.blockingIssues.length ?? "—"}
              />
            </div>

            <div className="mt-2 rounded-lg border border-neutral-200 bg-neutral-50/60 px-3 py-2">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                Contract Snapshot
              </p>
              <dl className="mt-1 space-y-1 text-xs">
                <div className="flex justify-between">
                  <dt className="text-neutral-500">Top Risk</dt>
                  <dd className="font-medium text-neutral-900">
                    {topRisk ? topRisk.category : "None"}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-neutral-500">Health</dt>
                  <dd className="font-medium text-neutral-900">
                    {intelligence?.healthScore != null
                      ? healthRatingLabel(intelligence.healthScore)
                      : "—"}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-neutral-500">Approval</dt>
                  <dd className="font-medium text-neutral-900">
                    {approval
                      ? approval.blockingIssues.length > 0
                        ? `${approval.blockingIssues.length} Blocking Issue${approval.blockingIssues.length === 1 ? "" : "s"}`
                        : "Ready"
                      : "—"}
                  </dd>
                </div>
              </dl>
            </div>

            {dates.filter((d) => d.found && d.date).length > 0 && (
              <div className="mt-2 rounded-lg border border-neutral-200 bg-neutral-50/60 px-3 py-2">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                  Key Dates
                </p>
                <dl className="mt-1 space-y-1 text-xs">
                  {dates
                    .filter((d) => d.found && d.date)
                    .map((d) => (
                      <div key={d.dateType} className="flex justify-between">
                        <dt className="capitalize text-neutral-500">{d.dateType}</dt>
                        <dd className="font-medium text-neutral-900">{formatDate(d.date as string)}</dd>
                      </div>
                    ))}
                </dl>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="mt-2.5 flex flex-wrap gap-3">
        <Link
          href={`/ask?contract=${contract.id}`}
          className="inline-flex items-center justify-center rounded-md bg-primary-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-primary-700 active:bg-primary-800"
        >
          Ask AI
        </Link>

        <Link
          href={`/compare?contract=${contract.id}`}
          className="inline-flex items-center justify-center rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 transition-colors hover:bg-neutral-200"
        >
          {contract.versions.length > 1 ? "Compare versions" : "Compare"}
        </Link>

        {documentUrl && (
          <button
            onClick={async () => {
              const result =
                await getDocumentUrl(
                  contract.id,
                  true
                );

              window.location.href =
                toAbsoluteUrl(
                  result.url
                );
            }}
            className="inline-flex items-center justify-center rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 transition-colors hover:bg-neutral-200"
          >
            Download PDF
          </button>
        )}

        <div className="relative">
          <button
            type="button"
            onClick={() => setIsMenuOpen((prev) => !prev)}
            aria-label="More actions"
            className="inline-flex h-9 w-9 items-center justify-center rounded-md bg-neutral-100 text-neutral-600 transition-colors hover:bg-neutral-200"
          >
            <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
          </button>
          {isMenuOpen && (
            <>
              <div className="fixed inset-0 z-10" onClick={() => setIsMenuOpen(false)} />
              <div className="absolute right-0 z-20 mt-1 w-44 rounded-md border border-neutral-200 bg-white py-1 shadow-md">
                <button
                  type="button"
                  onClick={() => {
                    setIsMenuOpen(false);
                    setDeleteError(null);
                    setDeleteModalOpen(true);
                  }}
                  className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-danger-700 hover:bg-danger-50"
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                  Delete Contract
                </button>
              </div>
            </>
          )}
        </div>
      </div>

      {hasFailed && (
        <div className="mt-4 rounded-lg border border-danger-200 bg-danger-50 px-4 py-3">
          <h2 className="text-sm font-semibold text-danger-700">
            AI processing failed
          </h2>

          <p className="mt-1 text-sm text-danger-700">
            {contract.errorMessage ??
              (
                "We couldn't process this "
                + "contract for AI features. "
                + "The original document is "
                + "still viewable below."
              )}
          </p>
        </div>
      )}

      <Card className="mt-6" padding="md">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-neutral-900">
            AI Analysis Modules
          </h2>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {intelligenceCards.map(
            (card) => (
              <IntelligenceCard
                key={card.title}
                {...card}
              />
            )
          )}
        </div>
      </Card>

      <VersionHistory
        shownVersionId={versionId}
        contractId={contract.id}
        currentVersionNumber={
          contract.versionNumber
        }
        versions={contract.versions}
      />

      <Card
        className="mt-4"
        padding="none"
      >
        <div className="flex items-center justify-between border-b border-neutral-200 px-4 py-3">
          <h2 className="text-sm font-semibold text-neutral-900">
            Document Preview
          </h2>

          <label className="flex items-center gap-1.5 text-sm text-neutral-600">
            <input
              type="checkbox"
              checked={showFindingsOverlay}
              onChange={toggleFindingsOverlay}
            />
            Show AI Findings
          </label>


          {documentUrl && (
            <a
              href={documentUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="text-sm font-medium text-primary-600 hover:underline"
            >
              Open Full Document
            </a>
          )}
        </div>

        {selectedFinding && (
          <div className="border-b border-neutral-200 bg-primary-50 px-4 py-3">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-sm font-semibold text-neutral-900">{selectedFinding.category}</p>
                <p className="mt-1 text-sm text-neutral-700">{selectedFinding.explanation}</p>
                {selectedFinding.suggestedWording && (
                  <p className="mt-1 text-sm text-primary-700">{selectedFinding.suggestedWording}</p>
                )}
              </div>
              <button
                onClick={() => setSelectedFinding(null)}
                className="text-neutral-400 hover:text-neutral-600"
              >
                ✕
              </button>
            </div>
          </div>
        )}
        
        <div className={initialPage ? "max-h-[80vh] overflow-y-auto" : "max-h-[350px] overflow-y-auto"}>
          <DocumentViewer
            contractId={contract.id}
            versionId={versionId}
            contractName={
              contract.name
            }
            fileName={
              contract.fileName
            }
            showHeader={false}
            onUrlChange={setDocumentUrl}
            jumpRequest={jumpRequest}
            highlight={initialHighlight ?? null}
            highlightedFindings={highlightedFindings}
            onFindingClick={(findingId) => {
              const finding = allFindings?.find((f) => f.id === findingId) ?? null;
              setSelectedFinding(finding);
            }}
          />
        </div>
      </Card>

      <Modal
        isOpen={deleteModalOpen}
        onClose={() => {
          if (!isDeleting) {
            setDeleteModalOpen(false);
            setDeleteError(null);
          }
        }}
        title="Delete contract?"
      >
        <p className="text-sm text-neutral-600">
          This will permanently delete{" "}
          <span className="font-medium text-neutral-900">
            {contract.name}
          </span>{" "}
          and all of its related data. This action cannot be undone.
        </p>

        {deleteError && (
          <p className="mt-3 text-sm text-danger-700">
            {deleteError}
          </p>
        )}

        <div className="mt-6 flex justify-end gap-3">
          <button
            type="button"
            disabled={isDeleting}
            onClick={() => {
              setDeleteModalOpen(false);
              setDeleteError(null);
            }}
            className="rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 hover:bg-neutral-200 disabled:opacity-50"
          >
            Cancel
          </button>

          <button
            type="button"
            disabled={isDeleting}
            onClick={handleDeleteContract}
            className="rounded-md bg-danger-600 px-4 py-2 text-sm font-medium text-white hover:bg-danger-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isDeleting ? "Deleting..." : "Delete Contract"}
          </button>
        </div>
      </Modal>

    </div>
  );
}

const STATUS_STYLES: Record<
  string,
  string
> = {
  ready:
    "bg-green-50 text-green-700",
  processing:
    "bg-primary-50 text-primary-700",
  uploaded:
    "bg-neutral-100 text-neutral-600",
  archived:
    "bg-neutral-100 text-neutral-500",
};

const STATUS_DOT_COLORS: Record<string, string> = {
  ready: "bg-green-500",
  processing: "bg-primary-500",
  uploaded: "bg-neutral-400",
  archived: "bg-neutral-400",
};

function KpiTile({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex h-[90px] flex-col justify-center rounded-lg border border-neutral-200 bg-white px-4">
      <p className="text-2xl font-bold text-neutral-900">{value}</p>
      <p className="mt-0.5 text-xs text-neutral-500">{label}</p>
    </div>
  );
}

function StatusBadge({ status, hasFailed }: { status: string; hasFailed: boolean }) {
  const style = hasFailed ? "bg-danger-50 text-danger-700" : STATUS_STYLES[status] ?? "bg-neutral-100 text-neutral-600";
  const dotColor = hasFailed ? "bg-danger-500" : STATUS_DOT_COLORS[status] ?? "bg-neutral-400";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${style}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dotColor}`} aria-hidden="true" />
      {hasFailed ? "Failed" : status}
    </span>
  );
}

const CARD_TONE_STYLES: Record<string, { border: string; icon: string; hoverBorder: string; hoverBg: string }> = {
  danger: {
    border: "border-danger-200",
    icon: "text-danger-600",
    hoverBorder: "hover:border-danger-400",
    hoverBg: "hover:bg-danger-50/50",
  },
  success: {
    border: "border-success-200",
    icon: "text-success-600",
    hoverBorder: "hover:border-success-400",
    hoverBg: "hover:bg-success-50/50",
  },
  primary: {
    border: "border-primary-200",
    icon: "text-primary-600",
    hoverBorder: "hover:border-primary-400",
    hoverBg: "hover:bg-primary-50/50",
  },
  neutral: {
    border: "border-neutral-200",
    icon: "text-neutral-500",
    hoverBorder: "hover:border-neutral-400",
    hoverBg: "hover:bg-neutral-50",
  },
};

function IntelligenceCard({
  title,
  description,
  highlight,
  href,
  active = false,
  icon: Icon,
  tone = "neutral",
}: {
  title: string;
  description: string;
  highlight?: string;
  href?: string;
  active?: boolean;
  icon: LucideIcon;
  tone?: "danger" | "success" | "primary" | "neutral";
}) {
  const toneStyle = CARD_TONE_STYLES[tone];
  const content = (
    <>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Icon
            className={`h-4 w-4 ${active ? toneStyle.icon : "text-neutral-400"}`}
            aria-hidden={true}
          />
          <h3 className="text-sm font-semibold text-neutral-900">
            {title}
          </h3>
        </div>
        <span
          className={
            active
              ? (
                  "rounded-full "
                  + "bg-green-50 px-2"
                  + "py-0.5 text-xs "
                  + "font-medium "
                  + "text-green-700"
                )
              : (
                  "rounded-full "
                  + "bg-neutral-100 px-2 "
                  + "py-0.5 text-xs "
                  + "font-medium "
                  + "text-neutral-500"
                )
          }
        >
          {active
            ? "Active"
            : "Coming Soon"}
        </span>
      </div>
      <p className="mt-1.5 text-sm text-neutral-500">
        {description}
      </p>
      {highlight && (
        <p className={`mt-1 text-xs font-semibold ${active ? toneStyle.icon : "text-neutral-500"}`}>
          {highlight}
        </p>
      )}
      {active && href && (
        <p className="mt-2 flex items-center gap-1 text-sm font-medium text-primary-600">
          View Analysis
          <ArrowRight
            className="h-3.5 w-3.5"
            aria-hidden={true}
          />
        </p>
      )}
    </>
  );
  if (active && href) {
    return (
      <Link
        href={href}
        className={`block cursor-pointer rounded-lg border ${toneStyle.border} p-4 shadow-sm transition-all hover:-translate-y-0.5 ${toneStyle.hoverBorder} ${toneStyle.hoverBg} hover:shadow-md`}
      >
        {content}
      </Link>
    );
  }
  return (
    <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-4 opacity-70">
      {content}
    </div>
  );
}