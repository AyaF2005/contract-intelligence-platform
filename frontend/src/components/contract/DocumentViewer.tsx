"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import Link from "next/link";
import Button from "@/components/Button";
import Spinner from "@/components/Spinner";
import { getDocumentUrl, toAbsoluteUrl } from "@/lib/api/contracts";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

// Refresh the link this often, comfortably before its 10-minute expiry
// (see Task: Wire up Azure Blob Storage / document-url endpoint).
const REFRESH_INTERVAL_MS = 8 * 60 * 1000;

export interface JumpRequest {
  page: number;
  // bumped on every click, even to the same page, so the effect below
  // always fires and re-scrolls into view - a plain page number wouldn't
  // change (and so wouldn't re-trigger the effect) on a repeat click to a
  // field whose source is on the page already showing
  nonce: number;
}

export interface HighlightedFinding {
  id: string;
  evidence: string;
  severity: "high" | "medium" | "low";
  pageNumber: number | null;
}

interface DocumentViewerProps {
  contractId: string;
  // set when a superseded version is being read rather than the current one
  versionId?: string;
  contractName: string;
  fileName: string;
  initialPage?: number;
  highlight?: string | null;
  showHeader?: boolean;
  onUrlChange?: (url: string | null) => void;
  // set by a parent that wants to jump the viewer to a specific page (e.g.
  // a summary field's "view source" link). Optional - the viewer works
  // standalone with its own Previous/Next controls either way.
  jumpRequest?: JumpRequest | null;
  // when supplied, every finding whose pageNumber matches the page
  // currently showing gets highlighted at once, color-coded by severity.
  // A single `highlight` string still works alongside this for a single,
  // specific passage (e.g. a citation jump).
  highlightedFindings?: HighlightedFinding[];
  onFindingClick?: (findingId: string) => void;
}

const HIGHLIGHT_STYLE = "background:rgba(250,204,21,0.45);color:inherit";

const SEVERITY_HIGHLIGHT_STYLE: Record<string, string> = {
  high: "background:rgba(248,113,113,0.4);color:inherit;cursor:pointer;",
  medium: "background:rgba(251,191,36,0.4);color:inherit;cursor:pointer;",
  low: "background:rgba(74,222,128,0.4);color:inherit;cursor:pointer;",
};

const ESCAPED: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
};

function flatten(text: string): string {
  return text.replace(/\s+/g, " ").trim().toLowerCase();
}

export function DocumentViewer({
  contractId,
  versionId,
  contractName,
  fileName,
  initialPage = 1,
  highlight = null,
  showHeader = true,
  onUrlChange,
  jumpRequest,
  highlightedFindings = [],
  onFindingClick,
}: DocumentViewerProps) {
  const [url, setUrl] = useState<string | null>(null);
  const [numPages, setNumPages] = useState<number | null>(null);
  const [currentPage, setCurrentPage] = useState(initialPage);
  const [isLoadingUrl, setIsLoadingUrl] = useState(true);
  const [error, setError] = useState<"not-found" | "load-failed" | null>(null);
  const [containerWidth, setContainerWidth] = useState<number>(0);

  // follows the caller when it points somewhere new, so a citation can send the
  // reader to the page it came from without remounting the whole document
  useEffect(() => {
    setCurrentPage(initialPage);
  }, [initialPage]);


  // Findings that actually belong on the page currently showing - the
  // only ones worth checking each text span against.
  const findingsOnThisPage = useMemo(
    () => highlightedFindings.filter((finding) => finding.pageNumber === currentPage),
    [highlightedFindings, currentPage]
  );

  // The text layer hands over one span at a time and a passage runs across
  // several, so each span is matched against the passage instead. When
  // multiple findings are active, the first one whose evidence contains
  // this span wins - real overlap between two findings' evidence on the
  // exact same short span is rare enough not to worry about.
  const markPassage = useMemo(() => {
    const singlePassage = flatten(highlight ?? "");
    const findingPassages = findingsOnThisPage.map((finding) => ({
      id: finding.id,
      passage: flatten(finding.evidence),
      severity: finding.severity,
    }));

    if (!singlePassage && findingPassages.length === 0) return undefined;

    return ({ str }: { str: string }) => {
      const escaped = str.replace(/[&<>"]/g, (character) => ESCAPED[character]);
      const span = flatten(str);
      if (span.length <= 3) return escaped;

      const matchedFinding = findingPassages.find((f) => f.passage.includes(span));
      if (matchedFinding) {
        const style = SEVERITY_HIGHLIGHT_STYLE[matchedFinding.severity];
        return `<mark style="${style}" data-finding-id="${matchedFinding.id}">${escaped}</mark>`;
      }

      if (singlePassage && singlePassage.includes(span)) {
        return `<mark style="${HIGHLIGHT_STYLE}">${escaped}</mark>`;
      }

      return escaped;
    };
  }, [highlight, findingsOnThisPage]);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const pageWrapperRef = useRef<HTMLDivElement | null>(null);

  // Event delegation: customTextRenderer returns raw HTML strings, not
  // real React elements, so there's no direct way to attach onClick to an
  // individual <mark>. Instead, one listener on the whole page catches
  // every click and checks whether it landed on a highlighted finding.
  useEffect(() => {
    const el = pageWrapperRef.current;
    if (!el || !onFindingClick) return;

    function handleClick(event: MouseEvent) {
      const target = event.target as HTMLElement;
      const mark = target.closest("mark[data-finding-id]");
      const findingId = mark?.getAttribute("data-finding-id");
      if (findingId) {
        onFindingClick?.(findingId);
      }
    }

    el.addEventListener("click", handleClick);
    return () => el.removeEventListener("click", handleClick);
  }, [onFindingClick]);

  const hasLoadedRef = useRef(false);
  const fetchUrl = useCallback(async () => {
    try {
      const result = await getDocumentUrl(contractId, false, versionId);
      const absoluteUrl = toAbsoluteUrl(result.url);
      hasLoadedRef.current = true;
      setUrl(absoluteUrl);
      setError(null);
      onUrlChange?.(absoluteUrl);
    } catch {
      // Only surface this as a hard failure on the very first load. A
      // background refresh that fails might just be a brief network blip -
      // the current link may still have a minute or two of life left.
      if (!hasLoadedRef.current) {
        setError("not-found");
      }
    } finally {
      setIsLoadingUrl(false);
    }
  }, [contractId, versionId, onUrlChange]);

  useEffect(() => {
    fetchUrl();
    const interval = setInterval(fetchUrl, REFRESH_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [fetchUrl]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width) setContainerWidth(width);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // True while a jump is pending a real scroll. Set when a jump is
  // requested, cleared once the target page has actually finished
  // rendering and we've scrolled to it - more reliable than a fixed delay,
  // since the PDF and the rest of the page load asynchronously and can
  // take a variable amount of time to settle.
  const pendingScrollRef = useRef(false);

  useEffect(() => {
    if (!jumpRequest) return;
    setCurrentPage(jumpRequest.page);
    pendingScrollRef.current = true;
    // only jumpRequest should trigger this - it changes (nonce) on every
    // click, including a repeat click to the currently-shown page
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jumpRequest]);

  function handlePageRenderSuccess() {
    if (!pendingScrollRef.current) return;
    pendingScrollRef.current = false;
    containerRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function handleDownload() {
    const result = await getDocumentUrl(contractId, true, versionId);
    window.location.href = toAbsoluteUrl(result.url);
  }

  function goToPreviousPage() {
    setCurrentPage((page) => Math.max(1, page - 1));
  }

  function goToNextPage() {
    setCurrentPage((page) => (numPages ? Math.min(numPages, page + 1) : page));
  }

  return (
    <div>
      {showHeader && (
        <div className="flex items-center justify-between border-b border-neutral-200 px-4 py-3">
          <Link href="/contracts" className="text-sm text-neutral-500 hover:underline">
            Back to contracts
          </Link>
          <span className="min-w-0 flex-1 truncate px-4 text-center text-sm font-medium text-neutral-900">
            {fileName}
          </span>
        {url ? (
          <button
            onClick={handleDownload}
            className="text-sm font-medium text-primary-600 hover:underline"
          >
            Download
          </button>
        ) : (
          <span />
        )}
      </div>
    )}
    
      <div ref={containerRef} className="flex justify-center bg-neutral-50 p-4">
        {isLoadingUrl ? (
          <div className="flex items-center justify-center py-16">
            <Spinner />
          </div>
        ) : error === "not-found" ? (
          <div className="py-16 text-center">
            <p className="text-sm font-medium text-danger-700">
              Original document not available
            </p>
            <p className="mt-1 text-sm text-neutral-500">
              The original file for this contract couldn&apos;t be found.
            </p>
          </div>
        ) : url ? (
          <Document
            file={url}
            onLoadSuccess={({ numPages }) => setNumPages(numPages)}
            onLoadError={() => setError("load-failed")}
            loading={
              <div className="flex items-center justify-center py-16">
                <Spinner />
              </div>
            }
          >
            {error === "load-failed" ? (
              <div className="py-16 text-center">
                <p className="text-sm font-medium text-danger-700">
                  This document failed to load
                </p>
                <p className="mt-1 text-sm text-neutral-500">
                  {contractName} may still be processing, or the file may be unavailable.
                </p>
                <Button className="mt-4" onClick={fetchUrl}>
                  Try again
                </Button>
              </div>
            ) : (
              containerWidth > 0 && (
                <div ref={pageWrapperRef}>
                  <Page
                    pageNumber={currentPage}
                    width={Math.min(containerWidth - 32, 800)}
                    customTextRenderer={markPassage}
                    onRenderSuccess={handlePageRenderSuccess}
                  />
                </div>
              )
            )}
          </Document>
        ) : null}
      </div>

      {numPages && !error && (
        <div className="flex items-center justify-between border-t border-neutral-200 px-4 py-3">
          <Button onClick={goToPreviousPage} disabled={currentPage <= 1}>
            Previous
          </Button>
          <span className="text-sm text-neutral-500">
            Page {currentPage} of {numPages}
          </span>
          <Button onClick={goToNextPage} disabled={currentPage >= numPages}>
            Next
          </Button>
        </div>
      )}
    </div>
  );
}

