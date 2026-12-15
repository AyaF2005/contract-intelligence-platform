import Link from "next/link";

import {
  AlertTriangle,
  ArrowLeft,
  HeartPulse,
  History,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import Card from "@/components/Card";

import type {
  Contract,
  RiskSeverity,
} from "@/types/contract";
import type {
  ContractHealthScore,
  HealthScoreContributor,
  HealthScoreRating,
} from "@/types/health-score";

interface HealthScoreViewProps {
  contract: Contract;
  healthScore: ContractHealthScore | null;
}

const ratingLabels: Record<
  HealthScoreRating,
  string
> = {
  excellent: "Excellent",
  good: "Good",
  concerning: "Concerning",
  critical: "Critical",
};

const ratingStyles: Record<
  HealthScoreRating,
  string
> = {
  excellent:
    "bg-green-50 text-green-700 border-green-200",
  good:
    "bg-primary-50 text-primary-700 border-primary-200",
  concerning:
    "bg-amber-50 text-amber-700 border-amber-200",
  critical:
    "bg-danger-50 text-danger-700 border-danger-200",
};

const severityStyles: Record<
  RiskSeverity,
  string
> = {
  high:
    "bg-danger-50 text-danger-700 border-danger-200",
  medium:
    "bg-amber-50 text-amber-700 border-amber-200",
  low:
    "bg-neutral-50 text-neutral-600 border-neutral-200",
};

const scoreColors: Record<
  HealthScoreRating,
  string
> = {
  excellent: "#16a34a",
  good: "#2563eb",
  concerning: "#d97706",
  critical: "#dc2626",
};

function formatDate(
  value: string
): string {
  return new Date(value).toLocaleString(
    "en-US",
    {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }
  );
}

function findingTypeLabel(
  contributor: HealthScoreContributor
): string {
  if (
    contributor.findingType ===
    "missing_protection"
  ) {
    return "Missing protection";
  }

  if (
    contributor.findingType ===
    "missing_clause"
  ) {
    return "Missing clause";
  }

  if (
    contributor.findingType ===
    "unfair_language"
  ) {
    return "Unfair language";
  }

  return "Risky language";
}

export function HealthScoreView({
  contract,
  healthScore,
}: HealthScoreViewProps) {
  return (
    <div className="p-6">
      <Link
        href={`/contracts/${contract.id}`}
        className="inline-flex items-center gap-1 text-sm text-neutral-500 hover:text-neutral-900 hover:underline"
      >
        <ArrowLeft
          className="h-4 w-4"
          aria-hidden={true}
        />
        Back to contract
      </Link>

      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <HeartPulse
              className="h-5 w-5 text-primary-600"
              aria-hidden={true}
            />
            <h1 className="text-xl font-semibold text-neutral-900">
              Contract Health Score
            </h1>
          </div>

          <p className="mt-1 text-sm text-neutral-500">
            {contract.name} · Version{" "}
            {contract.versionNumber}
          </p>
        </div>

        {healthScore && (
          <p className="text-xs text-neutral-500">
            Updated automatically{" "}
            {formatDate(
              healthScore.generatedAt
            )}
          </p>
        )}
      </div>

      {healthScore ? (
        <HealthScoreContent
          healthScore={healthScore}
        />
      ) : (
        <UnavailableScore />
      )}
    </div>
  );
}

function UnavailableScore() {
  return (
    <Card
      className="mt-6"
      padding="md"
    >
      <div className="flex flex-col items-center py-10 text-center">
        <div className="rounded-full bg-neutral-100 p-4">
          <HeartPulse
            className="h-8 w-8 text-neutral-400"
            aria-hidden={true}
          />
        </div>

        <h2 className="mt-4 text-base font-semibold text-neutral-900">
          Health score is not available yet
        </h2>

        <p className="mt-2 max-w-md text-sm text-neutral-500">
          The score will appear automatically
          after risk analysis finishes for this
          contract version.
        </p>
      </div>
    </Card>
  );
}

function HealthScoreContent({
  healthScore,
}: {
  healthScore: ContractHealthScore;
}) {
  const { breakdown } = healthScore;

  return (
    <>
      <div className="mt-6 grid gap-4 lg:grid-cols-[320px_1fr]">
        <Card padding="md">
          <div className="flex flex-col items-center text-center">
            <ScoreGauge
              score={healthScore.score}
              rating={healthScore.rating}
            />

            <span
              className={`mt-4 inline-flex rounded-full border px-3 py-1 text-sm font-semibold ${ratingStyles[healthScore.rating]}`}
            >
              {
                ratingLabels[
                  healthScore.rating
                ]
              }
            </span>

            <p className="mt-3 text-sm text-neutral-500">
              {breakdown.totalDeduction}{" "}
              points deducted from the
              baseline score.
            </p>
          </div>
        </Card>

        <Card padding="md">
          <div className="flex items-center gap-2">
            <Sparkles
              className="h-5 w-5 text-primary-600"
              aria-hidden={true}
            />
            <h2 className="text-sm font-semibold text-neutral-900">
              AI Recommendation
            </h2>
          </div>

          <p className="mt-3 text-base leading-7 text-neutral-700">
            {healthScore.recommendation}
          </p>

          <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <BreakdownMetric
              label="High risk"
              value={breakdown.highRisks}
              tone="danger"
            />
            <BreakdownMetric
              label="Medium risk"
              value={breakdown.mediumRisks}
              tone="warning"
            />
            <BreakdownMetric
              label="Low risk"
              value={breakdown.lowRisks}
              tone="neutral"
            />
            <BreakdownMetric
              label="Missing"
              value={
                breakdown.missingProtections
              }
              tone="primary"
            />
          </div>
        </Card>
      </div>

      <Card
        className="mt-4"
        padding="none"
      >
        <div className="flex items-center justify-between border-b border-neutral-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <AlertTriangle
              className="h-5 w-5 text-amber-600"
              aria-hidden={true}
            />
            <h2 className="text-sm font-semibold text-neutral-900">
              Score Contributors
            </h2>
          </div>

          <span className="text-xs text-neutral-500">
            {
              breakdown.contributors
                .length
            }{" "}
            finding
            {breakdown.contributors
              .length === 1
              ? ""
              : "s"}
          </span>
        </div>

        {breakdown.contributors.length >
        0 ? (
          <div className="divide-y divide-neutral-200">
            {breakdown.contributors.map(
              (contributor) => (
                <ContributorRow
                  key={
                    contributor.findingId
                  }
                  contributor={
                    contributor
                  }
                />
              )
            )}
          </div>
        ) : (
          <div className="flex flex-col items-center px-6 py-10 text-center">
            <ShieldCheck
              className="h-8 w-8 text-green-600"
              aria-hidden={true}
            />
            <p className="mt-3 text-sm font-medium text-neutral-900">
              No active findings affect this
              score.
            </p>
          </div>
        )}
      </Card>

      <Card
        className="mt-4"
        padding="md"
      >
        <div className="flex items-center gap-2">
          <History
            className="h-5 w-5 text-primary-600"
            aria-hidden={true}
          />
          <h2 className="text-sm font-semibold text-neutral-900">
            Score History
          </h2>
        </div>

        <div className="mt-4 space-y-4">
          {healthScore.history.map(
            (point) => (
              <div
                key={point.runId}
                className="grid grid-cols-[90px_1fr_auto] items-center gap-3"
              >
                <span className="text-xs text-neutral-500">
                  {new Date(
                    point.calculatedAt
                  ).toLocaleDateString(
                    "en-US",
                    {
                      month: "short",
                      day: "numeric",
                    }
                  )}
                </span>

                <div className="h-2 overflow-hidden rounded-full bg-neutral-100">
                  <div
                    className="h-full rounded-full transition-all"
                    style={{
                      width: `${point.score}%`,
                      backgroundColor:
                        scoreColors[
                          point.rating
                        ],
                    }}
                  />
                </div>

                <span className="w-8 text-right text-sm font-semibold text-neutral-900">
                  {point.score}
                </span>
              </div>
            )
          )}
        </div>
      </Card>
    </>
  );
}

function ScoreGauge({
  score,
  rating,
}: {
  score: number;
  rating: HealthScoreRating;
}) {
  const degrees = score * 3.6;

  return (
    <div
      className="relative flex h-44 w-44 items-center justify-center rounded-full"
      style={{
        background: `conic-gradient(${scoreColors[rating]} ${degrees}deg, #e5e7eb ${degrees}deg)`,
      }}
      role="img"
      aria-label={`Health score ${score} out of 100`}
    >
      <div className="flex h-36 w-36 flex-col items-center justify-center rounded-full bg-white">
        <span className="text-5xl font-bold text-neutral-900">
          {score}
        </span>
        <span className="mt-1 text-sm text-neutral-500">
          out of 100
        </span>
      </div>
    </div>
  );
}

function BreakdownMetric({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone:
    | "danger"
    | "warning"
    | "neutral"
    | "primary";
}) {
  const styles = {
    danger:
      "border-danger-200 bg-danger-50 text-danger-700",
    warning:
      "border-amber-200 bg-amber-50 text-amber-700",
    neutral:
      "border-neutral-200 bg-neutral-50 text-neutral-700",
    primary:
      "border-primary-200 bg-primary-50 text-primary-700",
  };

  return (
    <div
      className={`rounded-lg border px-3 py-3 ${styles[tone]}`}
    >
      <p className="text-2xl font-semibold">
        {value}
      </p>
      <p className="mt-1 text-xs font-medium">
        {label}
      </p>
    </div>
  );
}

function ContributorRow({
  contributor,
}: {
  contributor: HealthScoreContributor;
}) {
  return (
    <div className="grid gap-3 px-5 py-4 md:grid-cols-[120px_1fr_auto]">
      <div>
        <span
          className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-semibold capitalize ${severityStyles[contributor.severity]}`}
        >
          {contributor.severity}
        </span>

        <p className="mt-2 text-xs text-neutral-500">
          {findingTypeLabel(contributor)}
        </p>
      </div>

      <div>
        <h3 className="text-sm font-semibold text-neutral-900">
          {contributor.category}
        </h3>

        <p className="mt-1 text-sm leading-6 text-neutral-600">
          {contributor.explanation}
        </p>

        {contributor.suggestedWording && (
          <p className="mt-2 text-sm text-primary-700">
            Recommended:{" "}
            {
              contributor.suggestedWording
            }
          </p>
        )}
      </div>

      <div className="text-right">
        <span className="text-sm font-semibold text-danger-700">
          -{contributor.deduction}
        </span>
        <p className="text-xs text-neutral-500">
          points
        </p>
      </div>
    </div>
  );
}