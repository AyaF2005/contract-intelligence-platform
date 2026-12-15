import Link from "next/link";
import {
  Bell,
  CalendarX,
  RefreshCw,
  type LucideIcon,
} from "lucide-react";

import Card from "@/components/Card";
import EmptyState from "@/components/EmptyState";
import type {
  DeadlineItem,
  DeadlineUrgency,
} from "@/types/deadline";

interface UrgencyStyle {
  row: string;
  icon: string;
  badge: string;
}

const urgencyStyles: Record<
  DeadlineUrgency,
  UrgencyStyle
> = {
  overdue: {
    row: "border-l-danger-400 hover:bg-danger-50",
    icon: "bg-danger-100 text-danger-700",
    badge: "bg-danger-100 text-danger-700",
  },
  due_this_week: {
    row: "border-l-warning-400 hover:bg-warning-50",
    icon: "bg-warning-100 text-warning-700",
    badge: "bg-warning-100 text-warning-700",
  },
  next_30_days: {
    row: "border-l-primary-400 hover:bg-primary-50",
    icon: "bg-primary-100 text-primary-700",
    badge: "bg-primary-100 text-primary-700",
  },
  later: {
    row: "border-l-neutral-300 hover:bg-neutral-50",
    icon: "bg-neutral-100 text-neutral-600",
    badge: "bg-neutral-100 text-neutral-700",
  },
  needs_review: {
    row: "border-l-warning-400 hover:bg-warning-50",
    icon: "bg-warning-100 text-warning-700",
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

function formatDaysRemaining(
  days: number | null
): string | null {
  if (days === null) {
    return null;
  }

  if (days < 0) {
    const daysPast = Math.abs(days);

    return `${daysPast} ${
      daysPast === 1 ? "day" : "days"
    } past`;
  }

  if (days === 0) {
    return "Due today";
  }

  return `${days} ${
    days === 1 ? "day" : "days"
  } left`;
}

function getDateTypeIcon(
  dateType: DeadlineItem["dateType"]
): LucideIcon {
  if (dateType === "renewal") {
    return RefreshCw;
  }

  if (dateType === "notice") {
    return Bell;
  }

  return CalendarX;
}

function getDateTypeLabel(
  deadline: DeadlineItem
): string {
  if (deadline.dateType === "end") {
    return "Expiration";
  }

  if (deadline.dateType === "renewal") {
    return "Renewal / Extension";
  }

  return deadline.needsReview
    ? "Notice Period"
    : "Notice Deadline";
}

function getStatusLabel(
  deadline: DeadlineItem
): string {
  if (
    deadline.needsReview ||
    deadline.urgency === "needs_review"
  ) {
    return "Needs Review";
  }

  const isPast =
    deadline.daysRemaining !== null &&
    deadline.daysRemaining < 0;

  if (isPast) {
    if (deadline.dateType === "end") {
      return "Expired";
    }

    if (deadline.dateType === "renewal") {
      return "Renewal Passed";
    }

    return "Overdue";
  }

  if (deadline.dateType === "renewal") {
    return "Renewal Upcoming";
  }

  if (deadline.dateType === "end") {
    if (deadline.urgency === "due_this_week") {
      return "Expires Soon";
    }

    return "Upcoming Expiry";
  }

  if (deadline.urgency === "due_this_week") {
    return "Due This Week";
  }

  return "Notice Upcoming";
}

function extractPeriod(
  value: string
): string | null {
  const numericPeriod = value.match(
    /\b(\d+)\s*[- ]?(?:calendar\s+)?(day|days|week|weeks|month|months|year|years)\b/i
  );

  if (numericPeriod) {
    const amount = numericPeriod[1];
    const unit = numericPeriod[2]
      .toLowerCase()
      .replace(/s$/, "");

    return `${amount}-${unit}`;
  }

  const writtenNumbers: Record<string, number> = {
    one: 1,
    two: 2,
    three: 3,
    four: 4,
    five: 5,
    six: 6,
    seven: 7,
    eight: 8,
    nine: 9,
    ten: 10,
    twelve: 12,
    thirty: 30,
    sixty: 60,
    ninety: 90,
  };

  const writtenPeriod = value.match(
    /\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve|thirty|sixty|ninety)\s+(?:calendar\s+)?(day|days|week|weeks|month|months|year|years)\b/i
  );

  if (!writtenPeriod) {
    return null;
  }

  const amount =
    writtenNumbers[
      writtenPeriod[1].toLowerCase()
    ];

  const unit = writtenPeriod[2]
    .toLowerCase()
    .replace(/s$/, "");

  return `${amount}-${unit}`;
}

function formatPeriodPhrase(
  period: string
): string {
  const match = period.match(
    /^(\d+)-(.+)$/
  );

  if (!match) {
    return period;
  }

  const amount = Number(match[1]);
  const unit = match[2];

  return `${amount} ${unit}${
    amount === 1 ? "" : "s"
  }`;
}

function getReviewSummary(
  deadline: DeadlineItem
): string {
  const value = deadline.value ?? "";
  const period = extractPeriod(value);

  if (deadline.dateType === "end") {
    if (/completion/i.test(value)) {
      return "Expiration depends on project completion";
    }

    if (/termination/i.test(value)) {
      return "Expiration depends on termination terms";
    }

    return "Expiration date requires review";
  }

  if (deadline.dateType === "renewal") {
    if (/automatic(?:ally)? renew/i.test(value)) {
      return period
        ? `Automatic renewal with a ${period} term`
        : "Automatic renewal; reference date missing";
    }

    if (/up to/i.test(value) && period) {
      return `Optional extension for up to ${formatPeriodPhrase(
        period
      )}`;
    }

    if (/extend|extension/i.test(value)) {
      return period
        ? `Optional extension for ${formatPeriodPhrase(
            period
          )}`
        : "Optional contract extension";
    }

    return period
      ? `${formatPeriodPhrase(period)} renewal period`
      : "Renewal terms require review";
  }

  if (period) {
    return `${period} written notice required`;
  }

  return "Written notice period requires review";
}

interface UpcomingDeadlinesProps {
  deadlines: DeadlineItem[];
}

export function UpcomingDeadlines({
  deadlines,
}: UpcomingDeadlinesProps) {
  if (deadlines.length === 0) {
    return (
      <Card padding="none">
        <EmptyState
          title="No contract deadlines"
          description="Deadlines will appear after contract dates are extracted."
        />
      </Card>
    );
  }

  return (
    <Card
      padding="none"
      className="overflow-hidden divide-y divide-neutral-200"
    >
      {deadlines.map((deadline) => {
        const styles =
          urgencyStyles[deadline.urgency];

        const Icon = getDateTypeIcon(
          deadline.dateType
        );

        const daysText = formatDaysRemaining(
          deadline.daysRemaining
        );

        const isResolved =
          deadline.date !== null &&
          !deadline.needsReview;

        return (
          <Link
            key={`${deadline.contractId}-${deadline.dateType}`}
            href={`/contracts/${deadline.contractId}`}
            className={`flex flex-col gap-4 border-l-4 px-5 py-4 transition-colors sm:flex-row sm:items-center ${styles.row}`}
          >
            <div
              className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${styles.icon}`}
            >
              <Icon
                className="h-5 w-5"
                aria-hidden="true"
              />
            </div>

            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold text-neutral-900">
                {deadline.contractName}
              </p>

              <p className="mt-1 text-xs font-medium text-neutral-600">
                {getDateTypeLabel(deadline)}
              </p>

              {isResolved && deadline.date ? (
                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-neutral-500">
                  <span>
                    {formatDate(deadline.date)}
                  </span>

                  {daysText && (
                    <span>{daysText}</span>
                  )}

                  <span
                    className={`rounded-full px-2 py-0.5 font-medium ${
                      deadline.derived
                        ? "bg-primary-50 text-primary-700"
                        : "bg-neutral-100 text-neutral-600"
                    }`}
                  >
                    {deadline.derived
                      ? "Calculated"
                      : "Exact"}
                  </span>
                </div>
              ) : (
                <p className="mt-1.5 line-clamp-2 text-sm text-neutral-600">
                  {getReviewSummary(deadline)}
                </p>
              )}
            </div>

            <div className="shrink-0 sm:ml-4">
              <span
                className={`inline-flex rounded-full px-3 py-1 text-xs font-medium ${styles.badge}`}
              >
                {getStatusLabel(deadline)}
              </span>
            </div>
          </Link>
        );
      })}
    </Card>
  );
}