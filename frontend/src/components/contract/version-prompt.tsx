"use client";

import { Layers } from "lucide-react";
import type { VersionCandidate } from "@/lib/api/contracts";

/**
 * Put to the reader when an upload looks like a new draft of something already
 * held. Nothing is filed either way until one of these is chosen -- a guess
 * that turned out wrong should cost a click, not a corrupted history.
 */
export function VersionPrompt({
  fileName,
  candidate,
  onAddVersion,
  onKeepSeparate,
}: {
  fileName: string;
  candidate: VersionCandidate;
  onAddVersion: () => void;
  onKeepSeparate: () => void;
}) {
  return (
    <div className="rounded-xl border border-primary/30 bg-accent/50 p-4">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent">
          <Layers className="h-4 w-4 text-primary" aria-hidden="true" />
        </span>

        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-foreground">
            Is this a new version of {candidate.name}?
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">{fileName}</span> looks related because{" "}
            {candidate.reason} {candidate.name}. Filed as a version it can be compared with the
            drafts before it.
          </p>

          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onAddVersion}
              className="rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground transition-colors hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Add as version {candidate.nextVersion}
            </button>

            <button
              type="button"
              onClick={onKeepSeparate}
              className="rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              No, it&apos;s a separate contract
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
