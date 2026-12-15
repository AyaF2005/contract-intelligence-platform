"use client";
import { useState } from "react";
import Link from "next/link";
import { ShieldCheck, Check, AlertTriangle, AlertCircle, Sparkles } from "lucide-react";
import Card from "@/components/Card";
import { DocumentViewer, type JumpRequest } from "@/components/contract/DocumentViewer";
import type { Contract, ApprovalReview, ApprovalDecisionType, ApprovalIssue } from "@/types/contract";
import { submitApprovalDecision, downloadApprovalPackage } from "@/lib/api/approval-review";

interface ApprovalReviewViewProps {
  contract: Contract;
  review: ApprovalReview;
}

const decisionLabels: Record<ApprovalDecisionType, string> = {
  approve: "Approved",
  request_changes: "Changes Requested",
  reject: "Rejected",
};

const BANNER_STYLES = {
  pending: "border-primary-200 bg-gradient-to-br from-primary-50/60 to-white",
  approved: "border-success-200 bg-gradient-to-br from-success-50/70 to-white",
  changes: "border-warning-200 bg-gradient-to-br from-warning-50/70 to-white",
  rejected: "border-danger-200 bg-gradient-to-br from-danger-50/70 to-white",
};

function formatTimestamp(isoString: string): string {
  return new Date(isoString).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function issueSubtitle(issue: ApprovalIssue, isBlocking: boolean): string {
  if (issue.findingType === "missing_protection") return `Missing ${issue.category} protection`;
  if (issue.findingType === "missing_clause") return `Missing ${issue.category} clause`;
  return isBlocking ? "Approval blocked until resolved" : "Recommended before approval";
}

function EvidencePreview({ evidence }: { evidence: string | null }) {
  if (!evidence) return null;
  const preview = evidence.length > 100 ? `${evidence.slice(0, 100)}...` : evidence;
  return <p className="mt-0.5 text-xs italic text-neutral-500">&ldquo;{preview}&rdquo;</p>;
}



function ApprovalProgress({ state }: { state: "pending" | "decided" }) {
  const steps = [
    { label: "Analyzed", done: true },
    { label: "Decision", done: state === "decided", current: state === "pending" },
    { label: "Complete", done: state === "decided" },
  ];
  return (
    <div className="flex items-center gap-2">
      {steps.map((step, i) => (
        <div key={step.label} className="flex items-center gap-2">
          <div className="flex flex-col items-center gap-1">
            <span
              className={`flex h-7 w-7 items-center justify-center rounded-full text-xs font-bold transition-colors ${
                step.done
                  ? "bg-primary-600 text-white"
                  : step.current
                    ? "border-2 border-primary-500 text-primary-600"
                    : "border-2 border-neutral-200 text-neutral-400"
              }`}
            >
              {step.done ? <Check className="h-3.5 w-3.5" /> : i + 1}
            </span>
            <span className="text-[10px] font-medium text-neutral-500">{step.label}</span>
          </div>
          {i < steps.length - 1 && (
            <span className={`mb-4 h-0.5 w-8 ${step.done ? "bg-primary-500" : "bg-neutral-200"}`} />
          )}
        </div>
      ))}
    </div>
  );
}

export function ApprovalReviewView({ contract, review: initialReview }: ApprovalReviewViewProps) {
  const [review, setReview] = useState<ApprovalReview>(initialReview);
  const [pendingDecision, setPendingDecision] = useState<ApprovalDecisionType | null>(null);
  const [reasonDraft, setReasonDraft] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isDownloading, setIsDownloading] = useState(false);
  const [selectedIssue, setSelectedIssue] = useState<ApprovalIssue | null>(null);
  const [jumpNonce, setJumpNonce] = useState(0);

  function selectIssue(issue: ApprovalIssue) {
    setSelectedIssue(issue);
    setJumpNonce((n) => n + 1);
  }

  async function handleDownloadPackage() {
    setIsDownloading(true);
    try {
      await downloadApprovalPackage(contract.id);
    } catch {
      setSubmitError("Something went wrong generating the approval package. Please try again.");
    } finally {
      setIsDownloading(false);
    }
  }

  async function handleSubmitDecision() {
    if (!pendingDecision || reasonDraft.trim().length === 0) return;
    setIsSubmitting(true);
    setSubmitError(null);
    try {
      const record = await submitApprovalDecision(contract.id, pendingDecision, reasonDraft.trim());
      setReview((current) => ({ ...current, history: [record, ...current.history] }));
      setPendingDecision(null);
      setReasonDraft("");
    } catch {
      setSubmitError("Something went wrong recording this decision. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  }

  function startDecision(decision: ApprovalDecisionType) {
    setPendingDecision(decision);
  }

  const latestDecision = review.history[0] ?? null;
  const progressState: "pending" | "decided" = latestDecision ? "decided" : "pending";
  const bannerTone: keyof typeof BANNER_STYLES = !latestDecision
    ? "pending"
    : latestDecision.decision === "approve"
      ? "approved"
      : latestDecision.decision === "request_changes"
        ? "changes"
        : "rejected";

  // The single most important real finding to show highlighted in the
  // document - whichever the reviewer selected, or the first real blocking
  // issue, or the first attention issue if there are none. Never
  // fabricated - only shown when a real finding with real evidence exists.
  const defaultIssue = review.blockingIssues[0] ?? review.attentionIssues[0] ?? null;
  const activeIssue = selectedIssue ?? defaultIssue;
  const hasRealRecommendation = review.recommendation !== null;

  const heroHeadline = latestDecision
    ? latestDecision.decision === "approve"
      ? "Agreement approved."
      : latestDecision.decision === "request_changes"
        ? "Changes are on their way."
        : "Agreement rejected."
    : review.blockingIssues.length > 0
      ? `${review.blockingIssues.length} blocker${review.blockingIssues.length > 1 ? "s" : ""} stand${
          review.blockingIssues.length === 1 ? "s" : ""
        } between this agreement and approval.`
      : "Make the call with clarity.";

  const heroSubtext = latestDecision
    ? latestDecision.decision === "approve"
      ? "This agreement is cleared for the next step."
      : latestDecision.decision === "request_changes"
        ? "Your note is attached to the review packet for the legal team."
        : "This decision has been recorded in the approval trail."
    : review.explanation ?? "Every material signal is gathered here so approval takes minutes, not meetings.";

  return (
    <div className="relative mx-auto max-w-[1400px] p-6 pb-24">
      <div className="float-shape-container">
        <div
          className="float-shape h-72 w-72 bg-primary-300/20"
          style={{ top: "-40px", right: "8%" }}
        />
        <div
          className="float-shape h-64 w-64 bg-success-300/15"
          style={{ top: "420px", left: "2%", animationDelay: "4s" }}
        />
        <div
          className="float-shape h-56 w-56 bg-primary-200/15"
          style={{ top: "900px", right: "20%", animationDelay: "8s" }}
        />
      </div>

      <div className="relative z-10">
      {/* Top strip */}
      <div className="entrance-fade-up mb-6 flex items-center justify-between">
        <Link href={`/contracts/${contract.id}`} className="text-sm text-neutral-500 hover:underline">
          ← Back to {contract.name}
        </Link>
        <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-primary-600">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          Secure Approval Workspace
        </span>
      </div>

      {/* Hero banner */}
      <div
        className={`entrance-fade-up relative overflow-hidden rounded-2xl border p-8 transition-colors duration-500 ${BANNER_STYLES[bannerTone]}`}
        style={{ animationDelay: "80ms" }}
      >
        <div className="hero-grid-pattern pointer-events-none absolute inset-0" aria-hidden="true" />
        <div
          className="pointer-events-none absolute -bottom-16 right-[10%] h-40 w-40 rounded-full border border-primary-200/30"
          aria-hidden="true"
        />
        <div className="relative flex flex-wrap items-start justify-between gap-6">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-primary-600">
              Final Review · Decision Required
            </p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight text-neutral-900 sm:text-4xl">
              {heroHeadline}
            </h1>
            <p className="mt-2 max-w-md text-sm text-neutral-600">{heroSubtext}</p>
          </div>
          <ApprovalProgress state={progressState} />
        </div>
      </div>

      {!hasRealRecommendation && (
        <Card className="mt-4" padding="md">
          <p className="text-sm text-neutral-500">
            Not yet available - risk analysis hasn&apos;t run for this contract yet.
          </p>
        </Card>
      )}

      {hasRealRecommendation && (
        <>
          {/* Main 65/35 grid */}
          <div className="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-[1.6fr_1fr]">
            {/* Document panel */}
            <div className="entrance-fade-scale" style={{ animationDelay: "160ms" }}>
              <Card padding="none" className="relative overflow-hidden bg-gradient-to-b from-primary-50/30 to-neutral-100/50">
                {latestDecision?.decision === "approve" && (
                  <div className="approval-seal pointer-events-none absolute right-8 top-8 z-10 flex flex-col items-center rounded-xl border-[3px] border-success-500 bg-white/95 px-6 py-4 text-success-700 shadow-xl">
                    <div className="flex items-center gap-2">
                      <Check className="h-6 w-6" aria-hidden="true" />
                      <span className="text-xl font-extrabold tracking-wide">APPROVED</span>
                    </div>
                    <span className="mt-1 text-xs font-medium text-success-600">
                      {formatTimestamp(latestDecision.decidedAt)}
                    </span>
                    <span className="text-xs text-success-600">{latestDecision.decidedBy}</span>
                  </div>
                )}
                <div className="p-4 sm:p-8">
                  <DocumentViewer
                    contractId={contract.id}
                    contractName={contract.name}
                    fileName={contract.fileName}
                    showHeader={true}
                    jumpRequest={
                      activeIssue?.pageNumber != null
                        ? ({ page: activeIssue.pageNumber, nonce: jumpNonce } as JumpRequest)
                        : null
                    }
                    highlight={activeIssue?.evidence ?? null}
                  />
                </div>
              </Card>
              {activeIssue?.evidence ? (
                <p className="evidence-pulse-once mt-2 inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 text-xs font-medium text-primary-600">
                  ✦ AI Verified - highlighted passage is the real evidence behind this finding
                </p>
              ) : activeIssue ? (
                <p className="mt-2 text-xs font-medium text-neutral-500">
                  {activeIssue.findingType === "missing_protection" || activeIssue.findingType === "missing_clause"
                    ? "This flags something missing from the agreement - there's no specific passage to highlight."
                    : "No specific passage is linked to this finding."}
                </p>
              ) : null}
            </div>

            {/* Decision center */}
            <div className="entrance-fade-up sticky top-6 h-fit space-y-4" style={{ animationDelay: "260ms" }}>
              <Card padding="md">
                <div className="flex items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5 text-primary-500" aria-hidden="true" />
                  <p className="text-xs font-bold uppercase tracking-wider text-primary-600">
                    AI-Powered Analysis
                  </p>
                </div>
                <h2 className="mt-1 text-lg font-bold text-neutral-900">
                  {latestDecision ? "Decision recorded" : "Ready for your sign-off?"}
                </h2>

                {!latestDecision && (
                  <div className="mt-3 flex flex-wrap gap-4 text-sm">
                    <span className="text-neutral-600">
                      Readiness: <span className="font-semibold text-neutral-900">{review.readiness.percent}%</span>
                    </span>
                    {review.blockingIssues.length > 0 && (
                      <span className="text-danger-700">
                        {review.blockingIssues.length} Blocking Issue{review.blockingIssues.length > 1 ? "s" : ""}
                      </span>
                    )}
                    {review.attentionIssues.length > 0 && (
                      <span className="text-amber-700">{review.attentionIssues.length} Needing Attention</span>
                    )}
                  </div>
                )}

                {!latestDecision && (
                  <div className="mt-4 space-y-2">
                    {review.blockingIssues.length === 0 && review.attentionIssues.length === 0 && (
                      <div className="flex items-center gap-2.5 rounded-lg border border-neutral-200 border-l-4 border-l-success-500 bg-white p-3">
                        <Check className="h-4 w-4 shrink-0 text-success-600" aria-hidden="true" />
                        <span className="text-sm text-neutral-700">Low overall risk - no issues found</span>
                      </div>
                    )}
                    {review.blockingIssues.slice(0, 3).map((issue) => (
                      <button
                        key={issue.findingId}
                        onClick={() => selectIssue(issue)}
                        className={`flex w-full items-center justify-between gap-2.5 rounded-lg border border-neutral-200 border-l-4 bg-white p-3 text-left transition-colors hover:bg-neutral-50 ${
                          activeIssue?.findingId === issue.findingId ? "border-l-danger-600 ring-1 ring-danger-200" : "border-l-danger-500"
                        }`}
                      >
                        <span className="text-sm text-neutral-800">{issue.category}</span>
                        <span className="text-danger-500">→</span>
                      </button>
                    ))}
                    {review.blockingIssues.length === 0 &&
                      review.attentionIssues.slice(0, 3).map((issue) => (
                        <button
                          key={issue.findingId}
                          onClick={() => selectIssue(issue)}
                          className={`flex w-full items-center justify-between gap-2.5 rounded-lg border border-neutral-200 border-l-4 bg-white p-3 text-left transition-colors hover:bg-neutral-50 ${
                            activeIssue?.findingId === issue.findingId ? "border-l-warning-600 ring-1 ring-warning-200" : "border-l-warning-500"
                          }`}
                        >
                          <span className="text-sm text-neutral-800">{issue.category}</span>
                          <span className="text-warning-500">→</span>
                        </button>
                      ))}
                  </div>
                )}

                {latestDecision && (
                  <div className="mt-4 rounded-lg border border-neutral-200 bg-neutral-50 p-3">
                    <p className="text-sm font-semibold text-neutral-900">
                      {decisionLabels[latestDecision.decision]} by {latestDecision.decidedBy}
                    </p>
                    <p className="mt-0.5 text-xs text-neutral-500">
                      Recorded {formatTimestamp(latestDecision.decidedAt)} in the approval trail
                    </p>
                    <p className="mt-2 text-sm text-neutral-700">{latestDecision.reason}</p>
                  </div>
                )}

                {submitError && (
                  <div className="mt-3 rounded-md border border-danger-200 bg-danger-50 px-3 py-2 text-sm text-danger-700">
                    {submitError}
                  </div>
                )}

                {!latestDecision && pendingDecision && (
                  <div className="mt-4 space-y-2">
                    <p className="text-sm font-medium text-neutral-700">
                      {pendingDecision === "reject"
                        ? "Rejecting this agreement - a reason is required and will be recorded permanently:"
                        : `${decisionLabels[pendingDecision]} - a reason is required:`}
                    </p>
                    <textarea
                      value={reasonDraft}
                      onChange={(e) => setReasonDraft(e.target.value)}
                      placeholder="Add context for the next reviewer..."
                      className="w-full rounded-md border border-neutral-200 p-2 text-sm"
                      rows={3}
                      autoFocus
                    />
                    <div className="flex gap-2">
                      <button
                        onClick={handleSubmitDecision}
                        disabled={isSubmitting || reasonDraft.trim().length === 0}
                        className={`w-full rounded-md px-3 py-2 text-sm font-semibold text-white transition-transform hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-y-0 ${
                          pendingDecision === "reject" ? "bg-danger-600 hover:bg-danger-700" : "bg-primary-600 hover:bg-primary-700"
                        }`}
                      >
                        {isSubmitting ? "Saving..." : `Confirm ${decisionLabels[pendingDecision]}`}
                      </button>
                      <button
                        onClick={() => {
                          setPendingDecision(null);
                          setReasonDraft("");
                        }}
                        className="rounded-md border border-neutral-200 px-3 py-2 text-sm text-neutral-600 hover:bg-neutral-50"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {!latestDecision && !pendingDecision && (
                  <div className="mt-4 space-y-2">
                    <button
                      onClick={() => startDecision("approve")}
                      className="w-full rounded-md bg-primary-600 px-4 py-2.5 text-sm font-bold text-white transition-transform hover:-translate-y-0.5 hover:bg-primary-700"
                    >
                      ✓ Approve agreement →
                    </button>
                    <button
                      onClick={() => startDecision("request_changes")}
                      className="w-full rounded-md border border-neutral-300 bg-white px-4 py-2.5 text-sm font-semibold text-neutral-700 hover:bg-neutral-50"
                    >
                      Request changes
                    </button>
                    <button
                      onClick={() => startDecision("reject")}
                      className="w-full text-center text-xs font-medium text-danger-600 hover:underline"
                    >
                      Reject instead
                    </button>
                  </div>
                )}
              </Card>

              <button
                onClick={handleDownloadPackage}
                disabled={isDownloading}
                className="w-full rounded-md border border-neutral-200 bg-white px-3 py-2 text-xs font-medium text-neutral-600 hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isDownloading ? "Generating..." : "📄 Generate Approval Package"}
              </button>

              <div className="flex items-center gap-2.5 rounded-lg border border-primary-200 bg-primary-50/50 p-3 text-primary-700">
                <ShieldCheck className="h-5 w-5 shrink-0" aria-hidden="true" />
                <div>
                  <p className="text-sm font-semibold">Decision-ready brief</p>
                  <p className="text-xs text-primary-600">Every finding is linked to its real source evidence</p>
                </div>
              </div>
            </div>
          </div>

          {/* Decision Readiness */}
          <Card className="mt-12" padding="md">
            <div className="flex items-center gap-4">
              <span className="text-3xl font-bold text-neutral-900">{review.readiness.percent}%</span>
              <div>
                <h2 className="text-sm font-semibold text-neutral-900">Decision Readiness</h2>
                {review.blockingIssues.length > 0 && (
                  <p className="text-sm font-medium text-danger-700">
                    {review.blockingIssues.length} blocker{review.blockingIssues.length > 1 ? "s" : ""} remain
                  </p>
                )}
              </div>
            </div>
            <ul className="mt-3 grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
              {review.readiness.checklist.map((item) => (
                <li key={item.label} className="flex items-center gap-2 text-sm">
                  <span>{item.complete ? "✓" : "⚠"}</span>
                  <span className={item.complete ? "text-neutral-700" : "text-neutral-500"}>{item.label}</span>
                </li>
              ))}
            </ul>
          </Card>



          {/* Resolution plan / issues */}
          <Card className="mt-12 bg-amber-50/30" padding="md">
            {review.blockingIssues.length > 0 ? (
              <>
                <h2 className="text-sm font-semibold text-neutral-900">To Reach Approval</h2>
                <div className="mt-3 space-y-3">
                  {review.blockingIssues.map((issue) => (
                    <div
                      key={issue.findingId}
                      className="rounded-xl border border-neutral-200 bg-white p-4 shadow-sm transition-all hover:-translate-y-0.5 hover:shadow-md"
                    >
                      <div className="flex items-start gap-3">
                        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-danger-100 text-danger-600">
                          <AlertTriangle className="h-5 w-5" aria-hidden="true" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="text-base font-bold text-neutral-900">{issue.category}</p>
                          <p className="text-sm text-neutral-500">{issueSubtitle(issue, true)}</p>
                          <EvidencePreview evidence={issue.evidence} />
                          <div className="mt-3 flex gap-4">
                            <Link
                              href={`/contracts/${contract.id}/risks?finding=${issue.findingId}`}
                              className="text-xs font-semibold text-primary-600 hover:underline"
                            >
                              View Risk →
                            </Link>
                            {issue.pageNumber !== null && (
                              <Link
                                href={`/contracts/${contract.id}?page=${issue.pageNumber}${
                                  issue.evidence ? `&highlight=${encodeURIComponent(issue.evidence)}` : ""
                                }`}
                                className="text-xs font-semibold text-primary-600 hover:underline"
                              >
                                📄 View Clause →
                              </Link>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-sm text-green-700">✅ No blocking issues remain.</p>
            )}

            {review.attentionIssues.length > 0 && (
              <>
                <h2 className="mt-6 text-sm font-semibold text-neutral-900">Attention Required</h2>
                <div className="mt-3 space-y-3">
                  {review.attentionIssues.map((issue) => (
                    <div
                      key={issue.findingId}
                      className="rounded-xl border border-neutral-200 bg-white p-4 shadow-sm transition-all hover:-translate-y-0.5 hover:shadow-md"
                    >
                      <div className="flex items-start gap-3">
                        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-warning-100 text-warning-600">
                          <AlertCircle className="h-5 w-5" aria-hidden="true" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="text-base font-bold text-neutral-900">{issue.category}</p>
                          <p className="text-sm text-neutral-500">{issueSubtitle(issue, false)}</p>
                          <EvidencePreview evidence={issue.evidence} />
                          <div className="mt-3 flex gap-4">
                            <Link
                              href={`/contracts/${contract.id}/risks?finding=${issue.findingId}`}
                              className="text-xs font-semibold text-primary-600 hover:underline"
                            >
                              View Risk →
                            </Link>
                            {issue.pageNumber !== null && (
                              <Link
                                href={`/contracts/${contract.id}?page=${issue.pageNumber}${
                                  issue.evidence ? `&highlight=${encodeURIComponent(issue.evidence)}` : ""
                                }`}
                                className="text-xs font-semibold text-primary-600 hover:underline"
                              >
                                📄 View Clause →
                              </Link>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}

            {(review.blockingIssues.length > 0 || review.attentionIssues.length > 0) && (
              <Link
                href={`/contracts/${contract.id}/risks`}
                className="mt-3 inline-block text-xs font-medium text-primary-600 hover:underline"
              >
                View all in Risk Detection →
              </Link>
            )}
          </Card>

          {/* Review activity */}
          <Card className="mt-12" padding="md">
            <h2 className="text-sm font-semibold text-neutral-900">Review Activity</h2>
            <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                  AI Analysis
                </p>
                <p className="mt-1 text-sm font-semibold text-neutral-900">
                  {review.processingTimeline.length > 0
                    ? formatTimestamp(review.processingTimeline[review.processingTimeline.length - 1].timestamp)
                    : "Not run"}
                </p>
              </div>
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                  Last Human Review
                </p>
                <p className="mt-1 text-sm font-semibold text-neutral-900">
                  {review.history.length > 0 ? formatTimestamp(review.history[0].decidedAt) : "Not reviewed"}
                </p>
              </div>
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                  Approval Status
                </p>
                <p className="mt-1 text-sm font-semibold text-neutral-900">
                  {review.history.length > 0 ? decisionLabels[review.history[0].decision] : "Pending"}
                </p>
              </div>
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
                  Open Blockers
                </p>
                <p
                  className={`mt-1 text-sm font-semibold ${review.blockingIssues.length > 0 ? "text-danger-700" : "text-neutral-900"}`}
                >
                  {review.blockingIssues.length}
                </p>
              </div>
            </div>
          </Card>

          {/* Decision history */}
          <Card className="mt-12" padding="md">
            <h2 className="text-sm font-semibold text-neutral-900">Decision History</h2>
            {review.history.length === 0 ? (
              <div className="mt-2 border-l-2 border-neutral-200 pl-4">
                <p className="text-sm font-medium text-neutral-600">The approval trail is ready.</p>
                <p className="mt-1 text-sm text-neutral-500">
                  Once someone reviews, approves, rejects, or requests changes, their decision and
                  reasoning will appear here.
                </p>
              </div>
            ) : (
              <ul className="mt-2 space-y-2">
                {review.history.map((record, i) => (
                  <li key={i} className="text-sm">
                    <span className="font-medium text-neutral-900">{formatTimestamp(record.decidedAt)}</span>
                    <span className="text-neutral-500"> · {decisionLabels[record.decision]} by {record.decidedBy}</span>
                    <p className="text-neutral-600">{record.reason}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>

        </>
      )}
      </div>
    </div>
  );
}
