"use client";

import { Loader2, MessagesSquare, PanelLeftClose, Plus, Trash2 } from "lucide-react";
import type { ConversationSummary } from "@/types/conversation";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

function whenLabel(iso: string): string {
  const elapsed = Date.now() - new Date(iso).getTime();
  if (elapsed < MINUTE) return "just now";
  if (elapsed < HOUR) return `${Math.floor(elapsed / MINUTE)}m ago`;
  if (elapsed < DAY) return `${Math.floor(elapsed / HOUR)}h ago`;
  if (elapsed < 7 * DAY) return `${Math.floor(elapsed / DAY)}d ago`;
  return new Date(iso).toLocaleDateString();
}

export function ConversationList({
  conversations,
  loading,
  openId,
  onOpen,
  onDelete,
  onNew,
  onClose,
}: {
  conversations: ConversationSummary[];
  loading: boolean;
  openId: string | null;
  onOpen: (conversation: ConversationSummary) => void;
  onDelete: (conversation: ConversationSummary) => void;
  onNew: () => void;
  onClose: () => void;
}) {
  return (
    <section className="flex h-[60vh] min-w-0 flex-col rounded-2xl border border-border bg-card shadow-sm lg:h-auto lg:min-h-0">
      <div className="flex items-center gap-1 border-b border-border px-3 py-2.5">
        <button
          type="button"
          onClick={onClose}
          title="Hide conversations"
          aria-label="Hide conversations"
          className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <PanelLeftClose className="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          History
        </span>

        <button
          type="button"
          onClick={onNew}
          className="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-primary transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          New
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2">
        {loading ? (
          <div className="flex items-center justify-center py-10 text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          </div>
        ) : conversations.length === 0 ? (
          <div className="flex flex-col items-center gap-2 px-3 py-10 text-center text-muted-foreground">
            <MessagesSquare className="h-6 w-6" aria-hidden="true" />
            <p className="text-xs">Threads you start are kept here.</p>
          </div>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {conversations.map((conversation) => (
              <li key={conversation.id} className="group relative">
                <button
                  type="button"
                  onClick={() => onOpen(conversation)}
                  className={`w-full rounded-lg py-2 pl-2.5 pr-8 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    conversation.id === openId
                      ? "bg-accent text-accent-foreground"
                      : "hover:bg-secondary"
                  }`}
                >
                  <span className="block truncate text-sm text-foreground">
                    {conversation.title ?? "Empty thread"}
                  </span>
                  <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                    {conversation.contractId === null
                      ? "All contracts"
                      : (conversation.contractName ?? "Contract removed")}{" "}
                    · {whenLabel(conversation.updatedAt)}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => onDelete(conversation)}
                  aria-label={`Delete ${conversation.title ?? "this thread"}`}
                  // shown on hover so the list stays quiet until it is needed
                  className="absolute right-1.5 top-1.5 rounded-md p-1.5 text-muted-foreground opacity-0 transition-opacity hover:bg-danger-50 hover:text-danger-700 focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring group-hover:opacity-100"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
