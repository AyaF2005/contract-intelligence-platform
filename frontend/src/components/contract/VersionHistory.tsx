"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import Card from "@/components/Card";
import Button from "@/components/Button";
import { ApiError, uploadFile } from "@/lib/api-client";
import { MAX_FILE_SIZE_BYTES, MAX_FILE_SIZE_MB, ACCEPTED_FILE_ACCEPT_ATTR } from "@/lib/site-config";
import type { ContractVersionSummary } from "@/types/contract";

interface VersionHistoryProps {
  contractId: string;
  currentVersionNumber: number;
  versions: ContractVersionSummary[];
  // the version being read, when it is not the current one
  shownVersionId?: string;
}

type UploadState =
  | { kind: "idle" }
  | { kind: "uploading"; percent: number }
  | { kind: "error"; message: string };

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 409) {
    return "That file is already a version of this contract.";
  }
  if (err instanceof ApiError) {
    return err.message;
  }
  return "Something went wrong. Please try again.";
}

export function VersionHistory({
  contractId,
  currentVersionNumber,
  versions,
  shownVersionId,
}: VersionHistoryProps) {
  const router = useRouter();
  const fileInput = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<UploadState>({ kind: "idle" });

  function handleFile(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    // the input keeps its value, so picking the same file twice still fires
    event.target.value = "";
    if (!file) return;

    if (file.size > MAX_FILE_SIZE_BYTES) {
      setState({ kind: "error", message: `File must be a PDF under ${MAX_FILE_SIZE_MB} MB` });
      return;
    }

    setState({ kind: "uploading", percent: 0 });
    uploadFile(`/api/contracts/${contractId}/versions`, file, (percent) =>
      setState({ kind: "uploading", percent })
    )
      .then(() => {
        setState({ kind: "idle" });
        // the new version is processing, so pull the page's data again
        router.refresh();
      })
      .catch((err) => setState({ kind: "error", message: errorMessage(err) }));
  }

  return (
    <Card className="mt-4" padding="md">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-neutral-900">Versions</h2>
        <div>
          <input
            ref={fileInput}
            type="file"
            accept={ACCEPTED_FILE_ACCEPT_ATTR}
            onChange={handleFile}
            className="hidden"
          />
          <Button
            size="sm"
            variant="secondary"
            onClick={() => fileInput.current?.click()}
            isLoading={state.kind === "uploading"}
            disabled={state.kind === "uploading"}
          >
            {state.kind === "uploading" ? `Uploading ${state.percent}%` : "Upload new version"}
          </Button>
        </div>
      </div>

      {state.kind === "error" && (
        <p role="alert" className="mt-3 rounded-lg border border-danger-200 bg-danger-50 px-3 py-2 text-sm text-danger-700">
          {state.message}
        </p>
      )}

      <ul className="mt-3 divide-y divide-neutral-200 text-sm">
        {versions.map((version) => {
          const isCurrent = version.versionNumber === currentVersionNumber;
          const isShown = shownVersionId
            ? version.versionId === shownVersionId
            : isCurrent;
          // the current version is the page's default, so it needs no parameter
          const href = isCurrent
            ? `/contracts/${contractId}`
            : `/contracts/${contractId}?version=${version.versionId}`;

          return (
            <li key={version.versionId}>
              <Link
                href={href}
                aria-current={isShown ? "page" : undefined}
                className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md px-2 py-2 transition-colors hover:bg-neutral-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 ${
                  isShown ? "bg-neutral-50" : ""
                }`}
              >
                <span className="font-medium text-neutral-900">v{version.versionNumber}</span>
                {isCurrent && (
                  <span className="rounded-full bg-primary-100 px-2 py-0.5 text-xs font-medium text-primary-700">
                    Current
                  </span>
                )}
                {isShown && !isCurrent && (
                  <span className="rounded-full bg-neutral-200 px-2 py-0.5 text-xs font-medium text-neutral-700">
                    Reading
                  </span>
                )}
                <span className="min-w-0 flex-1 truncate text-neutral-700" title={version.fileName}>
                  {version.fileName}
                </span>
                <span className="text-neutral-500">{formatDate(version.uploadedAt)}</span>
                {version.processingStatus !== "done" && (
                  <span className="text-xs capitalize text-neutral-500">
                    {version.processingStatus === "failed" ? "Failed" : "Processing"}
                  </span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
