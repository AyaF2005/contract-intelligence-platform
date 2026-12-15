import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  CalendarDays,
  Clock3,
  FileSearch,
} from "lucide-react";

import { StatCard } from "@/components/dashboard/stat-card";
import { UpcomingDeadlines } from "@/components/dashboard/upcoming-deadlines";
import { get } from "@/lib/api-client";
import type { DeadlinesResponse } from "@/types/deadline";

export const dynamic = "force-dynamic";

export default async function DeadlinesPage() {
  const deadlines = await get<DeadlinesResponse>(
    "/api/contracts/deadlines",
    { cache: "no-store" }
  );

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

  const resolvedDeadlines = deadlines.items.filter(
    (item) => !item.needsReview && item.date !== null
  );

  const unresolvedDeadlines = deadlines.items.filter(
    (item) => item.needsReview || item.date === null
  );

  return (
    <div className="mx-auto w-full max-w-6xl px-6 py-8">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-primary-600 transition-colors hover:text-primary-700"
      >
        <ArrowLeft
          className="h-4 w-4"
          aria-hidden="true"
        />
        Back to Dashboard
      </Link>

      <header className="mt-5">
        <h1 className="text-2xl font-bold tracking-tight text-neutral-900">
          Contract Deadlines
        </h1>

        <p className="mt-1 text-sm text-neutral-500">
          Track expiration, renewal, and notice deadlines
          across all contracts.
        </p>
      </header>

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

      <section className="mt-8">
        <div className="mb-3 flex items-end justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-neutral-900">
              Deadline Timeline
            </h2>

            <p className="mt-1 text-sm text-neutral-500">
              Confirmed and calculated deadlines, ordered by
              date.
            </p>
          </div>

          <span className="shrink-0 text-sm text-neutral-500">
            {resolvedDeadlines.length}{" "}
            {resolvedDeadlines.length === 1
              ? "deadline"
              : "deadlines"}
          </span>
        </div>

        <UpcomingDeadlines
          deadlines={resolvedDeadlines}
        />
      </section>

      {unresolvedDeadlines.length > 0 && (
        <section className="mt-8">
          <div className="mb-3 flex items-end justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-neutral-900">
                Needs Review
              </h2>

              <p className="mt-1 text-sm text-neutral-500">
                Contract rules that do not provide enough
                information to calculate an exact date.
              </p>
            </div>

            <span className="shrink-0 text-sm text-warning-700">
              {unresolvedDeadlines.length}{" "}
              {unresolvedDeadlines.length === 1
                ? "item"
                : "items"}
            </span>
          </div>

          <UpcomingDeadlines
            deadlines={unresolvedDeadlines}
          />
        </section>
      )}
    </div>
  );
}