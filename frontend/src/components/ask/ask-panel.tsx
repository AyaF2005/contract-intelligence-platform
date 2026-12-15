"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Loader2,
  MessageCircleQuestion,
  PanelLeft,
  RotateCcw,
  Send,
  Globe,
  ListChecks,
  Clock,
  Sparkles,
} from "lucide-react";
import { get, post, ApiError } from "@/lib/api-client";
import { getContractDetail } from "@/lib/api/contracts";
import {
  deleteConversation,
  getConversation,
  getConversations,
} from "@/lib/api/conversations";
import { type Passage } from "./passage-result";
import { SourceStrip } from "./source-strip";
import { EvidencePanel, type EvidenceTab, type ShownDocument } from "./evidence-panel";
import { ConversationList } from "./conversation-list";
import { HistoryRail } from "./history-rail";
import { PanelEdge } from "./panel-edge";
import { ContractPicker, type ContractOption, type Scope } from "./contract-picker";
import { citedRanks } from "./citations";
import type { ConversationMessage, ConversationSummary } from "@/types/conversation";

interface ContractListResponse {
  items: (ContractOption & { status: string })[];
}

// grounded answers are written from the passages and cite them; general ones
// are the model's own knowledge; counted ones are totted up from what was
// extracted out of every contract rather than read out of any one passage
type AnswerMode = "grounded" | "general" | "counted";

interface AskResponse {
  conversation_id: string;
  passages: Passage[];
  answer: string | null;
  answer_mode: AnswerMode | null;
  message: string | null;
}

interface Turn {
  question: string;
  answer: string | null;
  answerMode: AnswerMode | null;
  // whether the question was asked of every contract, which decides how a
  // grounded answer is labelled
  everyContract: boolean;
  // empty on a thread reopened from history, which keeps answers but not the
  // passages they were written from
  passages: Passage[];
  message: string | null;
}

/** Stored messages alternate question then answer, but a question can stand alone. */
function toTurns(messages: ConversationMessage[], everyContract: boolean): Turn[] {
  const turns: Turn[] = [];
  for (let i = 0; i < messages.length; i += 1) {
    const message = messages[i];
    if (message.senderType !== "user") continue;

    const reply = messages[i + 1]?.senderType === "ai" ? messages[i + 1] : null;
    turns.push({
      question: message.text,
      answer: reply?.text ?? null,
      answerMode: reply?.answerMode ?? null,
      everyContract,
      passages: [],
      message: null,
    });
  }
  return turns;
}

/** Which source is open, kept by turn so reopening an older answer still points somewhere. */
interface Selection {
  turnIndex: number;
  rank: number;
}

type AskError = { kind: "not-ready" } | { kind: "failed"; message: string };

const LOADING_LINES = [
  "Reading through clauses…",
  "Cross-referencing sections…",
  "Ranking the closest matches…",
];

const ANSWER_UNAVAILABLE = "Couldn't write an answer this time.";

const PANEL_FOLDED_KEY = "ask.panelFolded";

/** How the panel was left, or null if the reader has never said. Storage can throw. */
function storedFold(): boolean | null {
  try {
    const stored = window.localStorage.getItem(PANEL_FOLDED_KEY);
    return stored === null ? null : stored === "true";
  } catch {
    return null;
  }
}

// starting points for someone who does not know what to ask yet
const SUGGESTED_QUESTIONS = [
  "How can this contract be terminated?",
  "What are the payment terms?",
  "Who are the parties to this agreement?",
  "Which law governs this contract?",
];

const SUGGESTED_ACROSS_CONTRACTS = [
  "What notice periods do these require?",
  "Which of these auto-renew?",
  "Where are the confidentiality obligations?",
  "Which laws govern these agreements?",
];

export function AskPanel() {
  // set when the reader came from a contract page, so the chat opens on it
  const askedAbout = useSearchParams().get("contract");

  const [contracts, setContracts] = useState<ContractOption[]>([]);
  const [contractsLoading, setContractsLoading] = useState(true);
  const [contractsError, setContractsError] = useState<string | null>(null);
  const [scopeNotice, setScopeNotice] = useState<string | null>(null);

  const [contractId, setContractId] = useState<Scope>(null);
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  // held between questions so the API reads a follow-up against the ones before it
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [askError, setAskError] = useState<AskError | null>(null);
  const [fileName, setFileName] = useState<string | null>(null);
  // the source a citation last pointed at, so the panel opens on it
  const [selection, setSelection] = useState<Selection | null>(null);
  const [panelTab, setPanelTab] = useState<EvidenceTab>("document");
  const [panelFolded, setPanelFolded] = useState(false);
  const [foldChosen, setFoldChosen] = useState(false);

  // read after mount so the server and the first client render agree
  useEffect(() => {
    const stored = storedFold();
    if (stored === null) return;
    setPanelFolded(stored);
    setFoldChosen(true);
  }, []);

  // until the reader says otherwise, an all-contracts thread starts folded --
  // those answers have no single document behind them
  useEffect(() => {
    if (!foldChosen) setPanelFolded(contractId === null);
  }, [contractId, foldChosen]);

  function foldPanel(folded: boolean) {
    setPanelFolded(folded);
    setFoldChosen(true);
    try {
      window.localStorage.setItem(PANEL_FOLDED_KEY, String(folded));
    } catch {
      // a browser refusing storage still gets the fold, just not the memory of it
    }
  }
  const [loadingLine, setLoadingLine] = useState(LOADING_LINES[0]);
  const lineTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const newestRef = useRef<HTMLDivElement | null>(null);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [history, setHistory] = useState<ConversationSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  useEffect(() => {
    // Only contracts that finished processing have embeddings to search against.
    get<ContractListResponse>("/api/contracts/?status=ready&page_size=100")
      .then((data) => {
        setContracts(data.items);
        setContractsLoading(false);
      })
      .catch((err) => {
        setContractsError(err instanceof ApiError ? err.message : "Couldn't load contracts.");
        setContractsLoading(false);
      });

    return () => {
      if (lineTimer.current) clearInterval(lineTimer.current);
    };
  }, []);

  const cited =
    selection && turns[selection.turnIndex]
      ? (turns[selection.turnIndex].passages[selection.rank - 1] ?? null)
      : null;
  // once only: after this the reader owns the scope, not the query string
  const scopeSeeded = useRef(false);
  useEffect(() => {
    if (scopeSeeded.current || askedAbout === null || contracts.length === 0) return;
    scopeSeeded.current = true;

    if (contracts.some((contract) => contract.id === askedAbout)) {
      setContractId(askedAbout);
    } else {
      // deleted, or not finished processing, so it has nothing to search yet
      setScopeNotice(
        "That contract can't answer questions yet, so every contract is being searched instead."
      );
    }
  }, [askedAbout, contracts]);

  const shownContractId = cited?.contract_id ?? contractId;

  useEffect(() => {
    setFileName(null);
    if (!shownContractId) return;

    let current = true;
    getContractDetail(shownContractId)
      .then((contract) => {
        if (current) setFileName(contract.fileName);
      })
      .catch(() => {
        // the document panel simply stays out of the way if this fails
        if (current) setFileName(null);
      });

    return () => {
      current = false;
    };
  }, [shownContractId]);

  // an answer carries its passages with it, so the newest question goes to the
  // top of the thread rather than the bottom, where it would scroll out of sight
  useEffect(() => {
    newestRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [turns.length, pending]);

  const refreshHistory = useCallback(() => {
    setHistoryLoading(true);
    getConversations()
      .then(setHistory)
      .catch(() => setHistory([]))
      .finally(() => setHistoryLoading(false));
  }, []);

  // only fetched once the list is actually on screen
  useEffect(() => {
    if (historyOpen) refreshHistory();
  }, [historyOpen, refreshHistory]);

  function startNewThread() {
    setTurns([]);
    setConversationId(null);
    setAskError(null);
    setSelection(null);
  }

  function openThread(conversation: ConversationSummary) {
    setAskError(null);
    setSelection(null);
    setContractId(conversation.contractId);
    setConversationId(conversation.id);
    getConversation(conversation.id)
      .then((thread) => setTurns(toTurns(thread.messages, thread.contractId === null)))
      .catch(() => {
        setTurns([]);
        setAskError({ kind: "failed", message: "Couldn't open that thread." });
      });
  }

  function removeThread(conversation: ConversationSummary) {
    deleteConversation(conversation.id)
      .then(() => {
        setHistory((previous) => previous.filter((c) => c.id !== conversation.id));
        if (conversation.id === conversationId) startNewThread();
      })
      .catch(() => setAskError({ kind: "failed", message: "Couldn't delete that thread." }));
  }

  function selectSource(turnIndex: number, rank: number) {
    setSelection({ turnIndex, rank });
    setPanelTab("document");
    // folding puts the document away, it does not put it out of reach
    if (panelFolded) foldPanel(false);
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    askQuestion(question);
  }

  function askQuestion(text: string) {
    const trimmed = text.trim();
    if (!trimmed || pending || noContracts) return;

    setQuestion("");
    setPending(trimmed);
    setAskError(null);

    let i = 0;
    setLoadingLine(LOADING_LINES[0]);
    if (lineTimer.current) clearInterval(lineTimer.current);
    lineTimer.current = setInterval(() => {
      i = (i + 1) % LOADING_LINES.length;
      setLoadingLine(LOADING_LINES[i]);
    }, 900);

    // no contract chosen means every contract, which is its own endpoint
    const path = contractId ? `/api/contracts/${contractId}/ask` : "/api/contracts/ask";

    post<AskResponse>(path, {
      question: trimmed,
      conversation_id: conversationId,
    })
      .then((res) => {
        if (res.conversation_id !== conversationId && historyOpen) refreshHistory();
        setConversationId(res.conversation_id);
        setTurns((previous) => [
          ...previous,
          {
            question: trimmed,
            answer: res.answer,
            answerMode: res.answer_mode,
            everyContract,
            passages: res.passages,
            message: res.message,
          },
        ]);
        setSelection(null);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 409) {
          setAskError({ kind: "not-ready" });
        } else {
          setAskError({
            kind: "failed",
            message: err instanceof ApiError ? err.message : "Something went wrong. Try again.",
          });
        }
      })
      .finally(() => {
        setPending(null);
        if (lineTimer.current) clearInterval(lineTimer.current);
      });
  }

  const citedPage = cited?.page_number ?? 1;
  // with nothing picked the panel stays on the newest answer
  const evidenceIndex = selection?.turnIndex ?? turns.length - 1;
  const evidenceTurn = evidenceIndex >= 0 ? (turns[evidenceIndex] ?? null) : null;
  const panelNote = evidenceNote(evidenceTurn);
  // spelled out rather than built up: Tailwind only compiles classes it can read
  const columns = historyOpen
    ? panelFolded
      ? "lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[16rem_minmax(0,1fr)_3.25rem]"
      : "lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[16rem_minmax(0,1fr)_minmax(0,26rem)]"
    : panelFolded
      ? "lg:grid-cols-[3.25rem_minmax(0,1fr)_3.25rem]"
      : "lg:grid-cols-[3.25rem_minmax(0,1fr)_minmax(0,26rem)]";
  const shownContract = contracts.find((c) => c.id === shownContractId);
  const shownDocument: ShownDocument | null =
    shownContract && fileName
      ? {
          contractId: shownContract.id,
          contractName: shownContract.name,
          fileName,
          page: citedPage,
          highlight: cited?.text ?? null,
        }
      : null;
  const noContracts = !contractsLoading && contracts.length === 0;
  const canAsk = !contractsLoading && !noContracts && question.trim().length > 0 && !pending;
  const askDisabled = contractsLoading || noContracts;
  const everyContract = contractId === null;

  return (
    <div className="flex flex-col gap-3 lg:h-full lg:min-h-0">
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-card px-4 py-2.5 shadow-sm">
        <h1 className="text-sm font-semibold tracking-tight text-brand">Ask your contracts</h1>

        <button
          type="button"
          onClick={() => setHistoryOpen((open) => !open)}
          aria-pressed={historyOpen}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden ${
            historyOpen
              ? "border-primary/30 bg-accent text-accent-foreground"
              : "border-border text-muted-foreground hover:bg-secondary hover:text-foreground"
          }`}
        >
          <PanelLeft className="h-3.5 w-3.5" aria-hidden="true" />
          History
        </button>

        <span className="text-sm text-muted-foreground">about</span>
        <ContractPicker
          contracts={contracts}
          value={contractId}
          loading={contractsLoading}
          disabled={askDisabled}
          onChange={(scope) => {
            setContractId(scope);
            setScopeNotice(null);
            // a thread belongs to one scope, so switching starts a new one
            startNewThread();
          }}
        />

        {turns.length > 0 && (
          <button
            type="button"
            onClick={startNewThread}
            className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            New thread
          </button>
        )}
      </div>

      {scopeNotice && (
        <p className="rounded-lg border border-warning-200 bg-warning-50 px-3 py-2 text-sm text-warning-800">
          {scopeNotice}
        </p>
      )}

      {contractsError && (
        <p className="rounded-lg border border-danger-200 bg-danger-50 px-3 py-2 text-sm text-danger-700">
          {contractsError}
        </p>
      )}

      <div className={`grid gap-3 lg:min-h-0 lg:flex-1 ${columns}`}>
        {historyOpen ? (
          <ConversationList
            conversations={history}
            loading={historyLoading}
            openId={conversationId}
            onOpen={openThread}
            onDelete={removeThread}
            onNew={startNewThread}
            onClose={() => setHistoryOpen(false)}
          />
        ) : (
          <HistoryRail onOpen={() => setHistoryOpen(true)} onNew={startNewThread} />
        )}

        <section className="flex h-[70vh] min-w-0 flex-col rounded-2xl border border-border bg-card shadow-sm lg:h-auto lg:min-h-0">
          <div aria-label="Conversation" className="flex-1 overflow-y-auto px-4 py-5 sm:px-5">
            <div
              className={`mx-auto flex flex-col gap-8 ${panelFolded ? "max-w-4xl" : ""}`}
            >
              {turns.map((turn, index) => (
                <div key={index} ref={index === turns.length - 1 && !pending ? newestRef : null}>
                  <Exchange
                    turn={turn}
                    selectedRank={selection?.turnIndex === index ? selection.rank : null}
                    onSelect={(rank) => selectSource(index, rank)}
                  />
                </div>
              ))}

              {pending && (
                <div ref={newestRef} className="flex flex-col gap-3">
                  <QuestionBubble question={pending} />
                  <div
                    role="status"
                    aria-live="polite"
                    className="flex items-center gap-3 self-start rounded-2xl rounded-bl-md border border-border bg-secondary px-4 py-3 text-sm text-muted-foreground"
                  >
                    <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
                    {loadingLine}
                  </div>
                </div>
              )}

              {askError?.kind === "not-ready" && (
                <div className="flex items-start gap-3 rounded-2xl border border-warning-200 bg-warning-50 px-4 py-3 text-sm text-warning-800">
                  <Clock className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                  <p>
                    <span className="font-semibold">{shownContract?.name ?? "That contract"}</span>{" "}
                    hasn&apos;t finished processing yet. Check back once analysis completes.
                  </p>
                </div>
              )}

              {askError?.kind === "failed" && (
                <div className="rounded-2xl border border-danger-200 bg-danger-50 px-4 py-3 text-sm text-danger-700">
                  {askError.message}
                </div>
              )}

              {turns.length === 0 && !pending && !askError && (
                <div className="flex flex-col items-center gap-3 px-6 py-16 text-center text-muted-foreground">
                  <MessageCircleQuestion className="h-8 w-8" aria-hidden="true" />
                  {noContracts ? (
                    <p className="text-sm">
                      No contracts have finished processing yet.{" "}
                      <Link href="/upload" className="font-medium text-primary hover:underline">
                        Upload one
                      </Link>{" "}
                      to get started.
                    </p>
                  ) : (
                    <p className="max-w-sm text-sm">
                      {everyContract
                        ? "Ask a question below and every contract is searched. Pick one above to keep the answer to it alone."
                        : "Ask a question below, then keep asking — each answer is written from this contract only."}
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="border-t border-border px-4 py-3 sm:px-5">
            <div className={`mx-auto ${panelFolded ? "max-w-4xl" : ""}`}>
            <form onSubmit={handleSubmit} className="flex gap-2">
              <label htmlFor="ask-question" className="sr-only">
                {turns.length > 0 ? "Your next question" : "Your question"}
              </label>
              <input
                id="ask-question"
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder={
                  turns.length > 0
                    ? "e.g. And what about termination for cause?"
                    : "e.g. Can the client terminate for convenience?"
                }
                disabled={askDisabled}
                className="w-full rounded-lg border border-border bg-background px-3 py-2.5 text-sm text-foreground placeholder:text-muted-foreground disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <button
                type="submit"
                disabled={!canAsk}
                className="inline-flex shrink-0 items-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground transition-colors hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Send className="h-4 w-4" aria-hidden="true" />
                Ask
              </button>
            </form>

            {turns.length === 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {(everyContract ? SUGGESTED_ACROSS_CONTRACTS : SUGGESTED_QUESTIONS).map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  onClick={() => askQuestion(suggestion)}
                  disabled={askDisabled || pending !== null}
                  className="rounded-full border border-border px-3 py-1 text-xs text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {suggestion}
                </button>
              ))}
            </div>
            )}

            {turns.length > 0 && (
              <p className="mt-2 text-xs text-muted-foreground">
                Follow-ups are read against the questions above them.
              </p>
            )}
            </div>
          </div>
        </section>

        <div
          className={`min-w-0 flex-col lg:min-h-0 ${historyOpen ? "hidden xl:flex" : "flex"}`}
        >
          {panelFolded ? (
            <PanelEdge
              sourceCount={evidenceTurn?.passages.length ?? 0}
              onOpen={() => foldPanel(false)}
            />
          ) : (
          <EvidencePanel
            tab={panelTab}
            onTabChange={setPanelTab}
            passages={evidenceTurn?.passages ?? []}
            question={evidenceTurn?.question ?? ""}
            selectedRank={selection?.turnIndex === evidenceIndex ? selection.rank : null}
            onSelect={(rank) => evidenceIndex >= 0 && selectSource(evidenceIndex, rank)}
            document={shownDocument}
            note={panelNote}
            onFold={() => foldPanel(true)}
          />
          )}
        </div>
      </div>
    </div>
  );
}

function evidenceNote(turn: Turn | null): string | null {
  if (turn === null || turn.passages.length > 0) return null;

  if (turn.answerMode === "counted") {
    return "Counted from the dates, risks and clauses extracted from every contract, so there is no passage to open.";
  }
  if (turn.answerMode === "general") {
    return "Answered from general knowledge, so nothing was taken from your contracts.";
  }
  // a thread reopened from history keeps its answers but not what they were written from
  return "Passages aren't kept with a saved thread. Ask again to see them.";
}

function QuestionBubble({ question }: { question: string }) {
  return (
    <p className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-primary px-4 py-2.5 text-sm text-primary-foreground shadow-sm">
      {question}
    </p>
  );
}

function Exchange({
  turn,
  selectedRank,
  onSelect,
}: {
  turn: Turn;
  selectedRank: number | null;
  onSelect: (rank: number) => void;
}) {
  const grounded = turn.answerMode === "grounded";
  const counted = turn.answerMode === "counted";
  // only a grounded answer's markers point at anything
  const ranks = grounded ? citedRanks(turn.answer, turn.passages.length) : [];

  return (
    <div className="flex flex-col gap-3">
      <QuestionBubble question={turn.question} />

      <div className="flex max-w-[95%] flex-col gap-2.5 self-start">
        <div
          className={`rounded-2xl rounded-bl-md border px-4 py-3 ${
            grounded || counted
              ? "border-border bg-secondary"
              : "border-dashed border-border bg-card"
          }`}
        >
          <div
            className={`mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide ${
              grounded || counted ? "text-primary" : "text-muted-foreground"
            }`}
          >
            {counted ? (
              <>
                <ListChecks className="h-3.5 w-3.5" aria-hidden="true" />
                Counted across your contracts
              </>
            ) : grounded ? (
              <>
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                {turn.everyContract ? "From your contracts" : "From this contract"}
              </>
            ) : (
              <>
                <Globe className="h-3.5 w-3.5" aria-hidden="true" />
                General answer
              </>
            )}
          </div>
          <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">
            {turn.answer ?? ANSWER_UNAVAILABLE}
          </p>
          {turn.answer && counted && (
            <p className="mt-2 text-xs text-muted-foreground">
              Counted from the dates, risks and clauses extracted from each contract, not from a
              passage, so there is nothing to cite.
            </p>
          )}
          {turn.answer && !grounded && !counted && (
            <p className="mt-2 text-xs text-muted-foreground">
              {turn.everyContract
                ? "Not taken from your contracts, so nothing here is a term of any of them."
                : "Not taken from this contract, so nothing here is one of its terms."}
            </p>
          )}
        </div>

        {grounded && ranks.length > 0 && (
          <SourceStrip
            passages={turn.passages}
            ranks={ranks}
            selected={selectedRank}
            showContract={turn.everyContract}
            onSelect={onSelect}
          />
        )}
      </div>
    </div>
  );
}
