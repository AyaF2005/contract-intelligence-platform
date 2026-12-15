"use client";

import { ChevronLeft, FileText } from "lucide-react";

/**
 * The folded evidence panel. It keeps the way back on screen, and says how much
 * is behind it, so folding reads as put away rather than gone.
 */
export function PanelEdge({ sourceCount, onOpen }: { sourceCount: number; onOpen: () => void }) {
  return (
    <div className="hidden min-w-0 flex-col items-center gap-3 rounded-2xl border border-border bg-card py-3 shadow-sm lg:flex">
      <button
        type="button"
        onClick={onOpen}
        title="Show the document"
        className="flex flex-col items-center gap-2 rounded-lg border border-primary/25 bg-accent px-1.5 py-3 text-xs font-semibold text-accent-foreground transition-colors hover:border-primary hover:bg-primary hover:text-primary-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
        <span className="[writing-mode:vertical-rl]">Document</span>
      </button>

      {sourceCount > 0 && (
        <span
          className="flex items-center gap-1 text-[11px] text-muted-foreground [writing-mode:vertical-rl]"
          aria-label={`${sourceCount} passages behind this answer`}
        >
          <FileText className="h-3 w-3" aria-hidden="true" />
          {sourceCount}
        </span>
      )}
    </div>
  );
}
