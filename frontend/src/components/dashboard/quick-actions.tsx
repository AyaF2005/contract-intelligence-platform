import Link from "next/link";
import {
  ArrowLeftRight,
  FileText,
  MessageCircleQuestion,
  Sparkles,
} from "lucide-react";

import Card from "@/components/Card";

const actions = [
  {
    label: "Ask Contract AI",
    description: "Find answers across your agreements.",
    href: "/ask",
    icon: MessageCircleQuestion,
  },
  {
    label: "Compare Contracts",
    description: "Review contract terms side by side.",
    href: "/compare",
    icon: ArrowLeftRight,
  },
  {
    label: "Browse Contracts",
    description: "Open your complete contract library.",
    href: "/contracts",
    icon: FileText,
  },
];

export function QuickActions() {
  return (
    <Card
      padding="none"
      className="overflow-hidden divide-y divide-neutral-200"
    >
      {actions.map(
        ({ label, description, href, icon: Icon }) => (
          <Link
            key={label}
            href={href}
            className="flex items-center gap-3 px-4 py-4 transition-colors hover:bg-primary-50"
          >
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
              <Icon
                className="h-5 w-5"
                aria-hidden="true"
              />
            </span>

            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold text-neutral-900">
                {label}
              </span>

              <span className="mt-0.5 block text-xs text-neutral-500">
                {description}
              </span>
            </span>

            <Sparkles
              className="h-4 w-4 shrink-0 text-primary-400"
              aria-hidden="true"
            />
          </Link>
        )
      )}
    </Card>
  );
}