import { type ReactNode } from "react";
import Card from "@/components/Card";

type StatCardTone = "primary" | "warning" | "danger";
const toneStyles: Record<StatCardTone, { icon: string; border: string; bg: string }> = {
  primary: { icon: "bg-primary-50 text-primary-600", border: "border-l-primary-500", bg: "from-primary-50/40" },
  warning: { icon: "bg-warning-50 text-warning-600", border: "border-l-warning-500", bg: "from-warning-50/40" },
  danger: { icon: "bg-danger-50 text-danger-600", border: "border-l-danger-500", bg: "from-danger-50/40" },
};
interface StatCardProps {
  icon: ReactNode;
  label: string;
  value: number;
  tone?: StatCardTone;
}
export function StatCard({ icon, label, value, tone = "primary" }: StatCardProps) {
  const toneStyle = toneStyles[tone];
  return (
    <Card
      padding="lg"
      className={`border-l-4 bg-gradient-to-br to-white transition-all hover:-translate-y-0.5 hover:shadow-md ${toneStyle.border} ${toneStyle.bg}`}
    >
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-neutral-500">{label}</p>
        <div
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${toneStyle.icon}`}
        >
          {icon}
        </div>
      </div>
      <p className="mt-3 text-4xl font-bold tracking-tight text-neutral-900">{value}</p>
    </Card>
  );
}
