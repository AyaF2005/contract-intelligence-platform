"use client";
import { useEffect, useState } from "react";
import { Search, Bell, History } from "lucide-react";
import { CommandPalette } from "@/components/CommandPalette";

export function TopNav() {
  const [isPaletteOpen, setIsPaletteOpen] = useState(false);

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setIsPaletteOpen(true);
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <>
      <header className="flex h-16 shrink-0 items-center gap-4 border-b border-border bg-card px-6">
        <button
          type="button"
          onClick={() => setIsPaletteOpen(true)}
          className="relative flex h-10 w-full min-w-0 max-w-xl items-center overflow-hidden rounded-lg border border-border bg-secondary/60 pl-10 pr-3 text-left text-sm text-muted-foreground transition-colors hover:bg-secondary focus:border-ring focus:outline-none focus:ring-2 focus:ring-ring/30"
        >
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <span className="truncate">Search contracts, analyses, or files...</span>
          <kbd className="ml-auto hidden shrink-0 rounded border border-border bg-card px-1.5 py-0.5 text-xs text-muted-foreground sm:inline-block">
            ⌘K
          </kbd>
        </button>
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            aria-label="Notifications"
            className="flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
          >
            <Bell className="h-5 w-5" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label="History"
            className="flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
          >
            <History className="h-5 w-5" aria-hidden="true" />
          </button>
          <div className="ml-2 flex items-center gap-3 border-l border-border pl-4">
            <div className="text-right">
              <p className="text-sm font-semibold leading-tight text-foreground">
                Alex Thompson
              </p>
              <p className="text-xs leading-tight text-muted-foreground">
                Senior Counsel
              </p>
            </div>
            <div
              className="flex h-9 w-9 items-center justify-center rounded-full bg-brand text-sm font-semibold text-brand-foreground"
              aria-hidden="true"
            >
              AT
            </div>
          </div>
        </div>
      </header>
      <CommandPalette isOpen={isPaletteOpen} onClose={() => setIsPaletteOpen(false)} />
    </>
  );
}

