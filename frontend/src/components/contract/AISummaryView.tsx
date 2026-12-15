"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Sparkles } from "lucide-react";
import Card from "@/components/Card";
import { SummaryPanel } from "@/components/contract/SummaryPanel";
import { DocumentViewer, type JumpRequest } from "@/components/contract/DocumentViewer";
import { getDocumentUrl, toAbsoluteUrl } from "@/lib/api/contracts";
import type { Contract } from "@/types/contract";

interface AISummaryViewProps {
  contract: Contract;
}

export function AISummaryView({ contract }: AISummaryViewProps) {
  const isReady = contract.status === "ready";
  const [documentUrl, setDocumentUrl] = useState<string | null>(null);
  const [jumpRequest, setJumpRequest] = useState<JumpRequest | null>(null);

  function jumpToPage(page: number) {
    setJumpRequest((previous) => ({
      page,
      nonce: (previous?.nonce ?? 0) + 1,
    }));
  }

  return (
    <div className="p-6">
      <Link
        href={`/contracts/${contract.id}`}
        className="inline-flex items-center gap-1 text-sm text-neutral-500 hover:text-neutral-900 hover:underline"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden={true} />
        Back to contract
      </Link>

      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-primary-600" aria-hidden={true} />
            <h1 className="text-xl font-semibold text-neutral-900">AI Summary</h1>
          </div>
          <p className="mt-1 text-sm text-neutral-500">
            {contract.name} · Version {contract.versionNumber}
          </p>
        </div>
      </div>

      <div className="mt-2">
        <SummaryPanel
          contractId={contract.id}
          isReady={isReady}
          onJumpToSource={jumpToPage}
        />
      </div>

      <Card className="mt-6" padding="none">
        <div className="flex items-center justify-between border-b border-neutral-200 px-4 py-3">
          <h2 className="text-sm font-semibold text-neutral-900">Document Preview</h2>
          {documentUrl && (
            <button
              onClick={async () => {
                const result = await getDocumentUrl(contract.id, true);
                window.location.href = toAbsoluteUrl(result.url);
              }}
              className="text-sm font-medium text-primary-600 hover:underline"
            >
              Download PDF
            </button>
          )}
        </div>

        <div className="max-h-[500px] overflow-y-auto">
          <DocumentViewer
            contractId={contract.id}
            contractName={contract.name}
            fileName={contract.fileName}
            showHeader={false}
            onUrlChange={setDocumentUrl}
            jumpRequest={jumpRequest}
          />
        </div>
      </Card>
    </div>
  );
}
