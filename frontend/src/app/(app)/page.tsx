import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Bell,
  CalendarDays,
  Clock3,
  FileSearch,
  UploadCloud,
  type LucideIcon,
} from "lucide-react";

import Card from "@/components/Card";
import { StatCard } from "@/components/dashboard/stat-card";
import { RecentContracts } from "@/components/dashboard/recent-contracts";
import { QuickActions } from "@/components/dashboard/quick-actions";
import { DocumentScene } from "@/components/dashboard/DocumentScene";
import { get } from "@/lib/api-client";
import type { ContractListResponse } from "@/types/contract";
import type {
  DeadlineItem,
  DeadlinesResponse,
} from "@/types/deadline";

export const dynamic = "force-dynamic";

const RECENT_CONTRACTS_LIMIT = 3;

type AttentionTone = "danger" | "warning";

interface AttentionItem {
  title: string;
  description: string;
  count: number;
  icon: LucideIcon;
  tone: AttentionTone;
}

const attentionToneStyles: Record<
  AttentionTone,
  {
    icon: string;
    badge: string;
  }
> = {
  danger: {
    icon: "bg-danger-50 text-danger-600",
    badge: "bg-danger-100 text-danger-700",
  },
  warning: {
    icon: "bg-warning-50 text-warning-600",
    badge: "bg-warning-100 text-warning-700",
  },
};

function parseCalendarDate(value: string): Date {
  const match = value.match(
    /^(\d{4})-(\d{2})-(\d{2})/
  );

  if (!match) {
    return new Date(value);
  }

  const [, year, month, day] = match;

  return new Date(
    Date.UTC(
      Number(year),
      Number(month) - 1,
      Number(day)
    )
  );
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).format(parseCalendarDate(value));
}

function getDeadlineTypeLabel(
  deadline: DeadlineItem
): string {
  if (deadline.dateType === "end") {
    return "Expiration date";
  }

  if (deadline.dateType === "renewal") {
    return "Renewal date";
  }

  return "Notice deadline";
}

export default async function DashboardPage() {
  const [recent, deadlines] = await Promise.all([
    get<ContractListResponse>(
      `/api/contracts/?page=1&page_size=${RECENT_CONTRACTS_LIMIT}&sort_by=uploaded_date&sort_order=desc`,
      { cache: "no-store" }
    ),
    get<DeadlinesResponse>(
      "/api/contracts/deadlines",
      { cache: "no-store" }
    ),
  ]);

  const overdueCount = deadlines.items.filter(
    (item) => item.urgency === "overdue"
  ).length;

  const dueThisWeekCount = deadlines.items.filter(
    (item) => item.urgency === "due_this_week"
  ).length;

  const next30DaysCount = deadlines.items.filter(
    (item) => item.urgency === "next_30_days"
  ).length;

  const needsReviewCount = deadlines.items.filter(
    (item) => item.needsReview
  ).length;

  const nextImportantDeadline = deadlines.items.find(
    (item) =>
      item.date !== null &&
      !item.needsReview &&
      item.daysRemaining !== null &&
      item.daysRemaining >= 0
  );

  const attentionItems: AttentionItem[] = [];

  if (overdueCount > 0) {
    attentionItems.push({
      title: "Review overdue deadlines",
      description:
        "Check expired contracts and missed notice deadlines.",
      count: overdueCount,
      icon: AlertTriangle,
      tone: "danger",
    });
  }

  if (dueThisWeekCount > 0) {
    attentionItems.push({
      title: "Deadlines due this week",
      description:
        "These deadlines require action within seven days.",
      count: dueThisWeekCount,
      icon: Clock3,
      tone: "warning",
    });
  }

  if (needsReviewCount > 0) {
    attentionItems.push({
      title: "Verify unresolved date rules",
      description:
        "Confirm rules that are missing a calculable date.",
      count: needsReviewCount,
      icon: FileSearch,
      tone: "warning",
    });
  }

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-8">
      <section className="relative overflow-hidden rounded-2xl border border-primary-200/60 bg-gradient-to-br from-primary-50/70 via-white to-white px-6 py-10 sm:px-10">
        <div className="hero-grid-pattern pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative grid grid-cols-1 items-center gap-8 lg:grid-cols-[1fr_1fr]">
          <div className="entrance-fade-up">
            <p className="text-xs font-bold uppercase tracking-wider text-primary-600">
              Contract Intelligence · Live Workspace
            </p>
            <h1 className="mt-3 text-4xl font-bold leading-[1.05] tracking-tight text-neutral-900 sm:text-5xl">
              From dense agreements{" "}
              <span className="bg-gradient-to-r from-primary-600 to-primary-400 bg-clip-text text-transparent">
                to clear decisions.
              </span>
            </h1>
            <p className="mt-4 max-w-md text-sm leading-relaxed text-neutral-600">
              Contract AI reads the fine print, surfaces what matters, and gives your team the
              confidence to move forward.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href="/upload"
                className="inline-flex items-center justify-center gap-2 rounded-md bg-primary-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:-translate-y-0.5 hover:bg-primary-700"
              >
                <UploadCloud className="h-4 w-4" aria-hidden="true" />
                Start New Analysis
              </Link>
              <Link
                href="/deadlines"
                className="inline-flex items-center justify-center gap-2 rounded-md border border-neutral-300 bg-white px-5 py-2.5 text-sm font-semibold text-neutral-700 transition-colors hover:bg-neutral-50"
              >
                <CalendarDays className="h-4 w-4" aria-hidden="true" />
                View Deadlines
              </Link>
            </div>
            <div className="mt-8 flex gap-6 text-xs font-semibold uppercase tracking-wide text-neutral-400">
              <span>01 Upload</span>
              <span>02 Understand</span>
              <span>03 Act</span>
            </div>
          </div>
          <DocumentScene />
        </div>
      </section>

      <section
        className="mt-8 grid grid-cols-2 gap-4 lg:grid-cols-4"
        aria-label="Deadline summary"
      >
        <StatCard
          icon={
            <AlertTriangle
              className="h-5 w-5"
              aria-hidden="true"
            />
          }
          label="Overdue"
          value={overdueCount}
          tone="danger"
        />

        <StatCard
          icon={
            <Clock3
              className="h-5 w-5"
              aria-hidden="true"
            />
          }
          label="Due This Week"
          value={dueThisWeekCount}
          tone="warning"
        />

        <StatCard
          icon={
            <CalendarDays
              className="h-5 w-5"
              aria-hidden="true"
            />
          }
          label="Next 30 Days"
          value={next30DaysCount}
        />

        <StatCard
          icon={
            <FileSearch
              className="h-5 w-5"
              aria-hidden="true"
            />
          }
          label="Needs Review"
          value={needsReviewCount}
          tone="warning"
        />
      </section>

      <div className="mt-8 grid gap-6 lg:grid-cols-3">
        <section className="lg:col-span-2">
          <div className="mb-3 flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-neutral-900">
                Action Center
              </h2>

              <p className="mt-1 text-sm text-neutral-500">
                Prioritized items requiring your attention.
              </p>
            </div>

            <Link
              href="/deadlines"
              className="shrink-0 text-sm font-medium text-primary-600 hover:text-primary-700"
            >
              View all
            </Link>
          </div>

          <Card
            padding="none"
            className="overflow-hidden divide-y divide-neutral-200"
          >
            {attentionItems.length > 0 ? (
              attentionItems.map((item) => {
                const Icon = item.icon;
                const styles =
                  attentionToneStyles[item.tone];

                return (
                  <Link
                    key={item.title}
                    href="/deadlines"
                    className="flex items-center gap-4 px-5 py-4 transition-colors hover:bg-neutral-50"
                  >
                    <span
                      className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-lg ${styles.icon}`}
                    >
                      <Icon
                        className="h-5 w-5"
                        aria-hidden="true"
                      />
                    </span>

                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold text-neutral-900">
                        {item.title}
                      </span>

                      <span className="mt-1 block text-xs text-neutral-500">
                        {item.description}
                      </span>
                    </span>

                    <span
                      className={`rounded-full px-2.5 py-1 text-xs font-medium ${styles.badge}`}
                    >
                      {item.count}
                    </span>

                    <ArrowRight
                      className="h-4 w-4 shrink-0 text-neutral-400"
                      aria-hidden="true"
                    />
                  </Link>
                );
              })
            ) : (
              <div className="px-5 py-8 text-center">
                <p className="text-sm font-semibold text-success-700">
                  No urgent actions
                </p>

                <p className="mt-1 text-xs text-neutral-500">
                  There are no overdue or unresolved
                  deadlines.
                </p>
              </div>
            )}
          </Card>
        </section>

        <section>
          <div className="mb-3">
            <h2 className="text-base font-semibold text-neutral-900">
              Next Important Deadline
            </h2>

            <p className="mt-1 text-sm text-neutral-500">
              Your nearest confirmed deadline.
            </p>
          </div>

          <Card
            padding="lg"
            className="flex min-h-44 flex-col"
          >
            {nextImportantDeadline?.date ? (
              <>
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-sm font-medium text-primary-600">
                      {getDeadlineTypeLabel(
                        nextImportantDeadline
                      )}
                    </p>

                    <p className="mt-2 text-xl font-semibold text-neutral-900">
                      {formatDate(
                        nextImportantDeadline.date
                      )}
                    </p>
                  </div>

                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
                    <Bell
                      className="h-5 w-5"
                      aria-hidden="true"
                    />
                  </span>
                </div>

                <p className="mt-2 truncate text-xs text-neutral-500">
                  {nextImportantDeadline.contractName}
                </p>

                <div className="mt-auto flex items-center justify-between gap-3 pt-5">
                  <span className="rounded-full bg-primary-50 px-2.5 py-1 text-xs font-medium text-primary-700">
                    {nextImportantDeadline.daysRemaining}{" "}
                    {nextImportantDeadline.daysRemaining === 1
                      ? "day"
                      : "days"}{" "}
                    left
                  </span>

                  <Link
                    href={`/contracts/${nextImportantDeadline.contractId}`}
                    className="text-xs font-medium text-primary-600 hover:text-primary-700"
                  >
                    View contract
                  </Link>
                </div>
              </>
            ) : (
              <div className="flex flex-1 flex-col items-center justify-center text-center">
                <CalendarDays
                  className="h-8 w-8 text-neutral-400"
                  aria-hidden="true"
                />

                <p className="mt-3 text-sm font-semibold text-neutral-900">
                  No upcoming deadline
                </p>

                <p className="mt-1 text-xs text-neutral-500">
                  Future deadlines will appear here.
                </p>
              </div>
            )}
          </Card>
        </section>
      </div>

      <div className="mt-8 grid gap-6 lg:grid-cols-3">
        <section className="lg:col-span-2">
          <div className="mb-3 flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-neutral-900">
                Continue Working
              </h2>

              <p className="mt-1 text-sm text-neutral-500">
                Recently uploaded contracts.
              </p>
            </div>

            <Link
              href="/contracts"
              className="shrink-0 text-sm font-medium text-primary-600 hover:text-primary-700"
            >
              View all
            </Link>
          </div>

          <RecentContracts contracts={recent.items} />
        </section>

        <section>
          <div className="mb-3">
            <h2 className="text-base font-semibold text-neutral-900">
              Analysis Tools
            </h2>

            <p className="mt-1 text-sm text-neutral-500">
              Continue with contract intelligence.
            </p>
          </div>

          <QuickActions />
        </section>
      </div>
    </div>
  );
}