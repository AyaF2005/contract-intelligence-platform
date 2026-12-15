"use client";
import { useEffect, useState } from "react";
import { UploadDropzone } from "./upload-dropzone";
import { UploadQueue } from "./upload-queue";
import { VersionPrompt } from "./version-prompt";
import { uploadFile, ApiError, get } from "@/lib/api-client";
import { getVersionCandidate, type VersionCandidate } from "@/lib/api/contracts";
import { useToast } from "@/components/ToastProvider";
import type { QueueItem } from "@/types/upload";
import type { ContractListResponse } from "@/types/contract";

type UploadResponse = {
  contract_id: string;
};

/** A file held back because it might belong to a contract already held. */
interface PendingFile {
  id: string;
  file: File;
  candidate: VersionCandidate;
}

const initialQueue: QueueItem[] = [];

function formatSize(bytes: number) {
  const mb = bytes / (1024 * 1024);
  return `${mb < 0.1 ? 0.1 : mb.toFixed(1)} MB`;
}

export function UploadPanel() {
  const [items, setItems] = useState<QueueItem[]>(initialQueue);
  const [pending, setPending] = useState<PendingFile[]>([]);
  const toast = useToast();

  // The queue is local component state, so navigating away and back would
  // otherwise lose it even though the contract is genuinely still
  // processing on the backend - re-derive it from real data on mount so
  // the rich processing view can pick back up where it left off.
  useEffect(() => {
    get<ContractListResponse>("/api/contracts/?status=processing&page_size=20")
      .then((data) => {
        const resumed: QueueItem[] = data.items.map((contract) => ({
          id: contract.id,
          contractId: contract.id,
          fileName: contract.name,
          sizeLabel: "",
          status: "processing",
          progress: 100,
        }));
        if (resumed.length > 0) {
          setItems((prev) => {
            const existingIds = new Set(prev.map((item) => item.contractId));
            const newOnes = resumed.filter((item) => !existingIds.has(item.contractId));
            return [...newOnes, ...prev];
          });
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function queueItemFor(id: string, file: File): QueueItem {
    return {
      id,
      fileName: file.name,
      sizeLabel: formatSize(file.size),
      status: "uploading",
      progress: 0,
    };
  }

  function send(id: string, file: File, path: string) {
    setItems((prev) => [queueItemFor(id, file), ...prev]);

    uploadFile<UploadResponse>(path, file, (percent) => {
      setItems((prev) => prev.map((it) => (it.id === id ? { ...it, progress: percent } : it)));
    })
      .then((response) => {
        setItems((prev) =>
          prev.map((it) =>
            it.id === id
              ? { ...it, contractId: response.contract_id, progress: 100, status: "processing" }
              : it
          )
        );
      })
      .catch((err) => {
        const message = err instanceof ApiError ? err.message : "Upload failed";
        toast.error(message);
        setItems((prev) => prev.filter((it) => it.id !== id));
      });
  }

  function addFiles(files: FileList | File[]) {
    Array.from(files).forEach((file, idx) => {
      const id = `${Date.now()}-${idx}-${file.name}`;

      // asked before anything is stored, so a yes needs no undoing
      getVersionCandidate(file.name).then((candidate) => {
        if (candidate === null) {
          send(id, file, "/api/contracts/");
          return;
        }
        setPending((prev) => [...prev, { id, file, candidate }]);
      });
    });
  }

  function decide(entry: PendingFile, path: string) {
    setPending((prev) => prev.filter((p) => p.id !== entry.id));
    send(entry.id, entry.file, path);
  }

  function removeItem(id: string) {
    setItems((prev) => prev.filter((i) => i.id !== id));
  }

  function clearAll() {
    setItems([]);
    setPending([]);
  }

  return (
    <div className="flex flex-col gap-8">
      <UploadDropzone onFiles={addFiles} />

      {pending.length > 0 && (
        <div className="flex flex-col gap-3">
          {pending.map((entry) => (
            <VersionPrompt
              key={entry.id}
              fileName={entry.file.name}
              candidate={entry.candidate}
              onAddVersion={() =>
                decide(entry, `/api/contracts/${entry.candidate.contractId}/versions`)
              }
              onKeepSeparate={() => decide(entry, "/api/contracts/")}
            />
          ))}
        </div>
      )}

      <UploadQueue items={items} onRemove={removeItem} onClearAll={clearAll} />
    </div>
  );
}