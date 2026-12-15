"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Search, LayoutGrid, UploadCloud, FileText, MessageCircleQuestion, ArrowLeftRight } from "lucide-react";
import { get } from "@/lib/api-client";
import type { ContractListResponse, ContractListItem } from "@/types/contract";

const DESTINATIONS = [
  { label: "Dashboard", href: "/", icon: LayoutGrid },
  { label: "Upload", href: "/upload", icon: UploadCloud },
  { label: "Contracts", href: "/contracts", icon: FileText },
  { label: "Ask", href: "/ask", icon: MessageCircleQuestion },
  { label: "Compare", href: "/compare", icon: ArrowLeftRight },
];

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
}

export function CommandPalette({ isOpen, onClose }: CommandPaletteProps) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [contracts, setContracts] = useState<ContractListItem[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const matchingDestinations = DESTINATIONS.filter((d) =>
    d.label.toLowerCase().includes(query.toLowerCase())
  );

  useEffect(() => {
    if (isOpen) {
      setQuery("");
      setContracts([]);
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen || query.trim().length === 0) {
      setContracts([]);
      return;
    }
    setIsSearching(true);
    const timeoutId = setTimeout(() => {
      const params = new URLSearchParams({ name: query, page: "1", page_size: "5" });
      get<ContractListResponse>(`/api/contracts/?${params.toString()}`)
        .then((data) => setContracts(data.items))
        .catch(() => setContracts([]))
        .finally(() => setIsSearching(false));
    }, 250);
    return () => clearTimeout(timeoutId);
  }, [query, isOpen]);

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    if (isOpen) document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  function go(href: string) {
    router.push(href);
    onClose();
  }

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[15vh]">
      <div className="fixed inset-0 bg-neutral-900/20" onClick={onClose} />
      <div className="relative w-full max-w-lg overflow-hidden rounded-xl border border-neutral-200 bg-white shadow-lg">
        <div className="flex items-center gap-3 border-b border-neutral-100 px-4 py-3">
          <Search className="h-4 w-4 shrink-0 text-neutral-400" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search contracts or jump to a page..."
            className="w-full text-sm text-neutral-900 placeholder:text-neutral-400 focus:outline-none"
          />
          <kbd className="shrink-0 rounded border border-neutral-200 px-1.5 py-0.5 text-xs text-neutral-400">
            Esc
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2">
          {matchingDestinations.length > 0 && (
            <div className="mb-1">
              <p className="px-2 py-1 text-xs font-medium uppercase tracking-wide text-neutral-400">
                Pages
              </p>
              {matchingDestinations.map(({ label, href, icon: Icon }) => (
                <button
                  key={href}
                  onClick={() => go(href)}
                  className="flex w-full items-center gap-3 rounded-md px-2 py-2 text-left text-sm text-neutral-700 hover:bg-neutral-100"
                >
                  <Icon className="h-4 w-4 text-neutral-400" aria-hidden="true" />
                  {label}
                </button>
              ))}
            </div>
          )}

          {query.trim().length > 0 && (
            <div>
              <p className="px-2 py-1 text-xs font-medium uppercase tracking-wide text-neutral-400">
                Contracts
              </p>
              {isSearching ? (
                <p className="px-2 py-2 text-sm text-neutral-400">Searching...</p>
              ) : contracts.length === 0 ? (
                <p className="px-2 py-2 text-sm text-neutral-400">No matching contracts</p>
              ) : (
                contracts.map((contract) => (
                  <button
                    key={contract.id}
                    onClick={() => go(`/contracts/${contract.id}`)}
                    className="flex w-full items-center gap-3 rounded-md px-2 py-2 text-left text-sm text-neutral-700 hover:bg-neutral-100"
                  >
                    <FileText className="h-4 w-4 shrink-0 text-neutral-400" aria-hidden="true" />
                    <span className="truncate">{contract.name}</span>
                  </button>
                ))
              )}
            </div>
          )}

          {query.trim().length === 0 && matchingDestinations.length === DESTINATIONS.length && (
            <p className="px-2 py-2 text-xs text-neutral-400">
              Type to search contracts, or jump to a page above.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
