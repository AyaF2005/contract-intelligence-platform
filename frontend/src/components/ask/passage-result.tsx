import { FileText } from "lucide-react";
import { HighlightedPassageText } from "./highlighted-passage-text";

export interface Passage {
  chunk_id: string;
  text: string;
  page_number: number | null;
  score: number;
  // set when the answer could have come from more than one contract
  contract_id?: string | null;
  contract_name?: string | null;
}

// A cosine score runs -1 to 1, but anything retrieved sits in roughly 0.3-1.0,
// so the bar spreads that range rather than the whole of it.
function relevancePercent(score: number) {
  const normalized = (score - 0.3) / 0.7;
  return Math.round(Math.min(1, Math.max(0, normalized)) * 100);
}

export function PassageResult({
  passage,
  rank,
  question,
  id,
  highlighted = false,
  onSelect,
}: {
  passage: Passage;
  rank: number;
  question: string;
  // set so a cited passage can be jumped to from the list of sources
  id?: string;
  highlighted?: boolean;
  // given when picking the passage opens it in the document
  onSelect?: () => void;
}) {
  const relevance = relevancePercent(passage.score);

  const body = (
    <>
      <div
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-foreground"
        aria-hidden="true"
      >
        {rank}
      </div>

      <div className="min-w-0 flex-1">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <FileText className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span className="truncate">
              {passage.contract_name ? `${passage.contract_name} · ` : ""}
              {passage.page_number != null ? `Page ${passage.page_number}` : "Page unknown"}
            </span>
          </div>

          <div
            className="flex items-center gap-2"
            title={`Relevance score ${passage.score.toFixed(2)}`}
          >
            <span className="text-xs font-medium text-muted-foreground">Match</span>
            <div className="h-1.5 w-16 overflow-hidden rounded-full bg-secondary">
              <div className="h-full rounded-full bg-primary" style={{ width: `${relevance}%` }} />
            </div>
          </div>
        </div>

        <p className="break-words text-sm leading-relaxed text-foreground">
          <HighlightedPassageText text={passage.text} question={question} />
        </p>
      </div>
    </>
  );

  return (
    <li
      id={id}
      className={`rounded-2xl border bg-card p-4 shadow-sm transition-colors ${
        highlighted ? "border-primary" : "border-border"
      }`}
    >
      {onSelect ? (
        <button
          type="button"
          onClick={onSelect}
          className="flex w-full gap-4 rounded-xl text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {body}
        </button>
      ) : (
        <div className="flex gap-4">{body}</div>
      )}
    </li>
  );
}
