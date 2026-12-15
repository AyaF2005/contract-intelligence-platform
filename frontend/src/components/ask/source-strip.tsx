"use client";

import type { Passage } from "./passage-result";

const PREVIEW_CHARS = 140;

function preview(text: string): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length <= PREVIEW_CHARS ? flat : `${flat.slice(0, PREVIEW_CHARS)}…`;
}

function label(passage: Passage, showContract: boolean): string {
  // naming the contract on every chip is noise when they all came from one
  if (showContract && passage.contract_name) return passage.contract_name;
  return passage.page_number != null ? `Page ${passage.page_number}` : "Page unknown";
}

/**
 * The passages an answer cited, as one line under it. Picking one opens it
 * beside the answer rather than pushing the next question further down.
 */
export function SourceStrip({
  passages,
  ranks,
  selected,
  showContract,
  onSelect,
}: {
  passages: Passage[];
  ranks: number[];
  selected: number | null;
  // the question was asked of every contract, so the answer spans several
  showContract: boolean;
  onSelect: (rank: number) => void;
}) {
  if (ranks.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">
        {ranks.length === 1 ? "Source" : "Sources"}
      </span>

      {ranks.map((rank) => {
        const passage = passages[rank - 1];
        const on = selected === rank;

        return (
          <button
            key={rank}
            type="button"
            onClick={() => onSelect(rank)}
            aria-pressed={on}
            title={preview(passage.text)}
            className={`group inline-flex max-w-full items-center gap-2 rounded-full border py-1 pl-1 pr-3 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              on
                ? "border-primary bg-accent text-accent-foreground"
                : "border-border bg-card text-foreground hover:border-primary/40 hover:bg-accent"
            }`}
          >
            <span
              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold transition-colors ${
                on
                  ? "bg-primary text-primary-foreground"
                  : "bg-secondary text-muted-foreground group-hover:bg-primary group-hover:text-primary-foreground"
              }`}
            >
              {rank}
            </span>

            <span className="truncate font-medium">{label(passage, showContract)}</span>

            {showContract && passage.contract_name && passage.page_number != null && (
              <span className="shrink-0 text-[11px] text-muted-foreground">
                p.{passage.page_number}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
