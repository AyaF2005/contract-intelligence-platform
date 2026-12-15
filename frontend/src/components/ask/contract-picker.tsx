"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Layers, Search } from "lucide-react";

export interface ContractOption {
  id: string;
  name: string;
}

/** null is every contract at once, rather than one of them. */
export type Scope = string | null;

export const ALL_CONTRACTS = "All contracts";

export function ContractPicker({
  contracts,
  value,
  loading,
  disabled,
  onChange,
}: {
  contracts: ContractOption[];
  value: Scope;
  loading: boolean;
  disabled: boolean;
  onChange: (scope: Scope) => void;
}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const container = useRef<HTMLDivElement | null>(null);
  const search = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;

    search.current?.focus();

    function onClickAway(event: MouseEvent) {
      if (!container.current?.contains(event.target as Node)) setOpen(false);
    }
    function onEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }

    document.addEventListener("mousedown", onClickAway);
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("mousedown", onClickAway);
      document.removeEventListener("keydown", onEscape);
    };
  }, [open]);

  const term = filter.trim().toLowerCase();
  const matches = term
    ? contracts.filter((contract) => contract.name.toLowerCase().includes(term))
    : contracts;

  const selected = value === null ? null : contracts.find((c) => c.id === value);
  const label = loading
    ? "Loading contracts…"
    : value === null
      ? ALL_CONTRACTS
      : (selected?.name ?? "Pick a contract");

  function choose(scope: Scope) {
    onChange(scope);
    setOpen(false);
    setFilter("");
  }

  return (
    <div ref={container} className="relative min-w-0 flex-1 sm:max-w-sm">
      <button
        type="button"
        onClick={() => setOpen((wasOpen) => !wasOpen)}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex w-full items-center gap-2 rounded-lg border border-border bg-background py-2 pl-3 pr-9 text-left text-sm text-foreground disabled:cursor-not-allowed disabled:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {value === null && !loading && (
          <Layers className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        )}
        <span className="truncate">{label}</span>
        <ChevronDown
          className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden="true"
        />
      </button>

      {open && (
        <div className="absolute left-0 right-0 top-full z-20 mt-1 overflow-hidden rounded-lg border border-border bg-card shadow-lg">
          <div className="flex items-center gap-2 border-b border-border px-3 py-2">
            <Search className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
            <input
              ref={search}
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder="Search contracts…"
              aria-label="Search contracts"
              className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
            />
          </div>

          <ul role="listbox" className="max-h-64 overflow-y-auto p-1">
            <Option
              selected={value === null}
              onSelect={() => choose(null)}
              name={ALL_CONTRACTS}
              hint="Search every contract at once"
            />

            {matches.map((contract) => (
              <Option
                key={contract.id}
                selected={contract.id === value}
                onSelect={() => choose(contract.id)}
                name={contract.name}
              />
            ))}

            {matches.length === 0 && (
              <li className="px-3 py-6 text-center text-xs text-muted-foreground">
                No contract matches that.
              </li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
}

function Option({
  selected,
  onSelect,
  name,
  hint,
}: {
  selected: boolean;
  onSelect: () => void;
  name: string;
  hint?: string;
}) {
  return (
    <li role="option" aria-selected={selected}>
      <button
        type="button"
        onClick={onSelect}
        className={`flex w-full items-start gap-2 rounded-md px-2.5 py-2 text-left transition-colors ${
          selected ? "bg-accent text-accent-foreground" : "hover:bg-secondary"
        }`}
      >
        <Check
          className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${selected ? "text-primary" : "invisible"}`}
          aria-hidden="true"
        />
        <span className="min-w-0">
          <span className="block truncate text-sm text-foreground">{name}</span>
          {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
        </span>
      </button>
    </li>
  );
}
