import {
  Bell,
  CalendarX,
  Play,
  RefreshCw,
  type LucideIcon,
} from "lucide-react";

import type {
  ContractDateItem,
  ContractDateType,
} from "@/types/deadline";

interface ContractDatesCardProps {
  dates: ContractDateItem[];
}

interface DateCardConfig {
  dateType: ContractDateType;
  title: string;
  icon: LucideIcon;
}

type CardTone =
  | "success"
  | "danger"
  | "primary"
  | "warning"
  | "neutral";

const DATE_CARDS: DateCardConfig[] = [
  {
    dateType: "start",
    title: "Effective Date",
    icon: Play,
  },
  {
    dateType: "end",
    title: "Expiration",
    icon: CalendarX,
  },
  {
    dateType: "renewal",
    title: "Renewal / Extension",
    icon: RefreshCw,
  },
  {
    dateType: "notice",
    title: "Notice Period",
    icon: Bell,
  },
];

const TONE_STYLES: Record<
  CardTone,
  {
    card: string;
    icon: string;
    badge: string;
  }
> = {
  success: {
    card: "border-success-200 bg-success-50",
    icon: "bg-success-100 text-success-700",
    badge: "bg-success-100 text-success-700",
  },
  danger: {
    card: "border-danger-200 bg-danger-50",
    icon: "bg-danger-100 text-danger-700",
    badge: "bg-danger-100 text-danger-700",
  },
  primary: {
    card: "border-primary-200 bg-primary-50",
    icon: "bg-primary-100 text-primary-700",
    badge: "bg-primary-100 text-primary-700",
  },
  warning: {
    card: "border-warning-200 bg-warning-50",
    icon: "bg-warning-100 text-warning-700",
    badge: "bg-warning-100 text-warning-700",
  },
  neutral: {
    card: "border-neutral-200 bg-neutral-50",
    icon: "bg-neutral-100 text-neutral-600",
    badge: "bg-neutral-100 text-neutral-700",
  },
};

function parseCalendarDate(value: string): Date {
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);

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
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(parseCalendarDate(value));
}

function calculateDaysRemaining(value: string): number {
  const targetDate = parseCalendarDate(value);

  const now = new Date();
  const todayUtc = Date.UTC(
    now.getFullYear(),
    now.getMonth(),
    now.getDate()
  );

  return Math.ceil(
    (targetDate.getTime() - todayUtc) /
      (1000 * 60 * 60 * 24)
  );
}

function findDate(
  dates: ContractDateItem[],
  dateType: ContractDateType
): ContractDateItem | undefined {
  return dates.find(
    (item) => item.dateType === dateType
  );
}

function extractPeriod(value: string): string | null {
  const numericPeriod = value.match(
    /\b(\d+)\s*[- ]?(day|days|week|weeks|month|months|year|years)\b/i
  );

  if (numericPeriod) {
    const amount = numericPeriod[1];
    const unit = numericPeriod[2].toLowerCase();

    return `${amount} ${unit}`;
  }

  const writtenPeriod = value.match(
    /\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*[- ]?(day|days|week|weeks|month|months|year|years)\b/i
  );

  if (writtenPeriod) {
    return `${writtenPeriod[1]} ${writtenPeriod[2]}`.toLowerCase();
  }

  return null;
}

function getPeriodLabel(
  item: ContractDateItem
): string | null {
  if (!item.value) {
    return null;
  }

  const numericPeriod = item.value.match(
    /\b(\d+)\s*[- ]?(day|days|week|weeks|month|months|year|years)\b/i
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
  };

  const writtenPeriod = item.value.match(
    /\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*[- ]?(day|days|week|weeks|month|months|year|years)\b/i
  );

  if (!writtenPeriod) {
    return null;
  }

  const amount =
    writtenNumbers[writtenPeriod[1].toLowerCase()];

  const unit = writtenPeriod[2]
    .toLowerCase()
    .replace(/s$/, "");

  return `${amount}-${unit}`;
}

function getUnresolvedSummary(
  item: ContractDateItem
): string {
  const value = item.value ?? "";
  const period = extractPeriod(value);

  switch (item.dateType) {
    case "start":
      return "Effective date requires review";

    case "end":
      if (/completion/i.test(value)) {
        return "Expires after project completion";
      }

      if (/termination/i.test(value)) {
        return "Expiration depends on termination terms";
      }

      return "Expiration date requires review";

    case "renewal":
      if (/automatic(?:ally)? renew/i.test(value)) {
        return period
          ? `Automatically renews for ${period} terms`
          : "Automatically renews for another term";
      }

      if (/extend|extension/i.test(value)) {
        return period
          ? `Extension available for up to ${period}`
          : "Contract extension is available";
      }

      return period
        ? `Renewal period: ${period}`
        : "Renewal terms require review";

    case "notice":
      if (period) {
        return `${period} written notice required`;
      }

      return "Written notice period requires review";
  }
}

function getMainText(
  item: ContractDateItem | undefined
): string {
  if (!item || !item.found) {
    return "Not identified";
  }

  if (item.date) {
    return formatDate(item.date);
  }

  return getUnresolvedSummary(item);
}

function getSupportingText(
  item: ContractDateItem | undefined
): string {
  if (!item || !item.found) {
    return "No relevant date found";
  }

  if (!item.date) {
    return "Exact date unavailable";
  }

  if (item.derived) {
    const period = getPeriodLabel(item);

    if (item.dateType === "renewal") {
      return period
        ? `${period} renewal term`
        : "Calculated renewal date";
    }

    if (item.dateType === "notice") {
      return period
        ? `${period} notice period`
        : "Calculated notice deadline";
    }

    return "Calculated from contract terms";
  }

  return "Exact contract date";
}

function getStatus(
  item: ContractDateItem | undefined
): {
  label: string;
  tone: CardTone;
} {
  if (!item || !item.found) {
    return {
      label: "Not Identified",
      tone: "neutral",
    };
  }

  if (!item.date || item.needsReview) {
    return {
      label: "Needs Review",
      tone: "warning",
    };
  }

  const daysRemaining =
    calculateDaysRemaining(item.date);

  if (item.dateType === "start") {
    if (daysRemaining <= 0) {
      return {
        label: "Effective",
        tone: "success",
      };
    }

    return {
      label:
        daysRemaining === 1
          ? "Starts tomorrow"
          : `Starts in ${daysRemaining} days`,
      tone: "primary",
    };
  }

  if (item.dateType === "end") {
    if (daysRemaining < 0) {
      return {
        label: "Expired",
        tone: "danger",
      };
    }

    if (daysRemaining === 0) {
      return {
        label: "Expires today",
        tone: "danger",
      };
    }

    return {
      label:
        daysRemaining === 1
          ? "Expires tomorrow"
          : `${daysRemaining} days left`,
      tone:
        daysRemaining <= 30
          ? "warning"
          : "primary",
    };
  }

  if (item.dateType === "renewal") {
    if (daysRemaining < 0) {
      return {
        label: "Renewal passed",
        tone: "neutral",
      };
    }

    return {
      label: "Renewal Upcoming",
      tone:
        daysRemaining <= 30
          ? "warning"
          : "primary",
    };
  }

  if (daysRemaining < 0) {
    return {
      label: "Overdue",
      tone: "danger",
    };
  }

  if (daysRemaining === 0) {
    return {
      label: "Due today",
      tone: "danger",
    };
  }

  return {
    label:
      daysRemaining === 1
        ? "1 day left"
        : `${daysRemaining} days left`,
    tone:
      daysRemaining <= 7
        ? "warning"
        : "primary",
  };
}

export function ContractDatesCard({
  dates,
}: ContractDatesCardProps) {
  return (
    <section className="overflow-hidden rounded-xl border border-neutral-200 bg-white">
      <div className="flex items-start justify-between gap-4 border-b border-neutral-200 px-5 py-4">
        <div>
          <h2 className="text-base font-semibold text-neutral-900">
            Key Dates
          </h2>

          <p className="mt-1 text-sm text-neutral-500">
            Important dates and terms extracted from this
            contract.
          </p>
        </div>

        <span className="shrink-0 rounded-full bg-primary-50 px-3 py-1 text-xs font-medium text-primary-700">
          Extracted dates
        </span>
      </div>

      <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4">
        {DATE_CARDS.map((config) => {
          const item = findDate(
            dates,
            config.dateType
          );

          const status = getStatus(item);
          const styles = TONE_STYLES[status.tone];
          const Icon = config.icon;

          return (
            <article
              key={config.dateType}
              className={`flex min-h-56 flex-col rounded-xl border p-4 ${styles.card}`}
            >
              <div className="flex items-center gap-3">
                <span
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${styles.icon}`}
                >
                  <Icon
                    className="h-5 w-5"
                    aria-hidden="true"
                  />
                </span>

                <h3 className="text-sm font-medium text-neutral-700">
                  {config.title}
                </h3>
              </div>

              <div className="mt-4">
                <p className="line-clamp-2 text-base font-semibold leading-6 text-neutral-900">
                  {getMainText(item)}
                </p>

                <p className="mt-1 text-sm text-neutral-500">
                  {getSupportingText(item)}
                </p>
              </div>

              <div className="mt-auto pt-5">
                <span
                  className={`inline-flex rounded-full px-3 py-1 text-xs font-medium ${styles.badge}`}
                >
                  {status.label}
                </span>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}