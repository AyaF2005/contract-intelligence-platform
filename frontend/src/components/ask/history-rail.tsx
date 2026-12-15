"use client";

import { PanelLeft, Plus } from "lucide-react";

/**
 * The collapsed history. It keeps the two controls reachable without spending
 * a full column on a list the reader is not looking at.
 */
export function HistoryRail({ onOpen, onNew }: { onOpen: () => void; onNew: () => void }) {
  return (
    <div className="hidden min-w-0 flex-col items-center gap-2 rounded-2xl border border-border bg-card py-3 shadow-sm lg:flex">
      <RailButton label="Show conversations" onClick={onOpen}>
        <PanelLeft className="h-4 w-4" aria-hidden="true" />
      </RailButton>

      <span className="h-px w-5 bg-border" aria-hidden="true" />

      <RailButton label="New thread" onClick={onNew}>
        <Plus className="h-4 w-4" aria-hidden="true" />
      </RailButton>
    </div>
  );
}

function RailButton({
  label,
  onClick,
  children,
}: {
  label: string;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className="flex h-8 w-8 items-center justify-center rounded-lg border border-border text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {children}
    </button>
  );
}
