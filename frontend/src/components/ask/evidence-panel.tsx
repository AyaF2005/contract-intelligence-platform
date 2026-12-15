"use client";

import { BookOpen, ChevronRight, FileSearch } from "lucide-react";
import { DocumentViewer } from "@/components/contract/DocumentViewer";
import { PassageResult, type Passage } from "./passage-result";

export type EvidenceTab = "document" | "sources";

export interface ShownDocument {
  contractId: string;
  contractName: string;
  fileName: string;
  page: number;
  highlight: string | null;
}

/**
 * Everything an answer was written from, beside the answer rather than under
 * it. The document tab opens on the cited page; the sources tab ranks every
 * passage the question retrieved, not only the ones the answer used.
 */
export function EvidencePanel({
  tab,
  onTabChange,
  passages,
  question,
  selectedRank,
  onSelect,
  document,
  note,
  onFold,
}: {
  tab: EvidenceTab;
  onTabChange: (tab: EvidenceTab) => void;
  passages: Passage[];
  question: string;
  selectedRank: number | null;
  onSelect: (rank: number) => void;
  document: ShownDocument | null;
  // why there is nothing to show, when there isn't
  note: string | null;
  onFold: () => void;
}) {
  const showing = document === null && tab === "document" ? "sources" : tab;

  return (
    <aside className="flex h-[32rem] min-w-0 flex-col rounded-2xl border border-border bg-card shadow-sm lg:h-auto lg:min-h-0 lg:flex-1">
      <div className="flex shrink-0 items-center gap-1 border-b border-border px-2 pt-2">
        <Tab
          active={showing === "document"}
          disabled={document === null}
          onClick={() => onTabChange("document")}
        >
          Document
        </Tab>
        <Tab active={showing === "sources"} onClick={() => onTabChange("sources")}>
          Sources{passages.length > 0 ? ` (${passages.length})` : ""}
        </Tab>

        <button
          type="button"
          onClick={onFold}
          title="Fold the panel away"
          aria-label="Fold the panel away"
          className="mb-1.5 ml-auto hidden rounded-lg border border-border p-1.5 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:block"
        >
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      {showing === "document" && document !== null ? (
        <>
          <p className="flex shrink-0 items-center gap-1 border-b border-border px-3 py-2 text-xs text-muted-foreground">
            <span className="truncate font-medium text-foreground">{document.contractName}</span>
            <span className="shrink-0">· page {document.page}</span>
          </p>
          <div className="min-h-0 flex-1 overflow-y-auto">
            <DocumentViewer
              contractId={document.contractId}
              contractName={document.contractName}
              fileName={document.fileName}
              initialPage={document.page}
              highlight={document.highlight}
              showHeader={false}
            />
          </div>
        </>
      ) : passages.length > 0 ? (
        <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden p-3">
          <ul className="flex flex-col gap-3">
            {passages.map((passage, i) => (
              <PassageResult
                key={passage.chunk_id}
                passage={passage}
                rank={i + 1}
                question={question}
                highlighted={selectedRank === i + 1}
                onSelect={() => onSelect(i + 1)}
              />
            ))}
          </ul>
        </div>
      ) : (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 px-6 py-10 text-center text-muted-foreground">
          {note ? <FileSearch className="h-6 w-6" /> : <BookOpen className="h-6 w-6" />}
          <p className="max-w-[22rem] text-xs">
            {note ?? "Ask a question and the passages behind the answer show up here."}
          </p>
        </div>
      )}
    </aside>
  );
}

function Tab({
  active,
  disabled = false,
  onClick,
  children,
}: {
  active: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      className={`rounded-t-lg border-b-2 px-3 pb-2 pt-1.5 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-40 ${
        active
          ? "border-primary text-primary"
          : "border-transparent text-muted-foreground hover:text-foreground"
      }`}
    >
      {children}
    </button>
  );
}
