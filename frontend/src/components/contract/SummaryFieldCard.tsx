"use client";

import { useState } from "react";
import { MapPin, Pencil } from "lucide-react";
import Button from "@/components/Button";
import { useToast } from "@/components/ToastProvider";
import { ApiError } from "@/lib/api-client";
import { updateSummaryField } from "@/lib/api/summary";
import { SUMMARY_FIELD_LABELS } from "@/types/contract";
import type { SummaryField } from "@/types/contract";

interface SummaryFieldCardProps {
  contractId: string;
  field: SummaryField;
  onUpdated: (field: SummaryField) => void;
  onJumpToSource: (page: number) => void;
}

function formatEditedAt(iso: string): string {
  return new Date(iso).toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function SummaryFieldCard({
  contractId,
  field,
  onUpdated,
  onJumpToSource,
}: SummaryFieldCardProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [draftValue, setDraftValue] = useState(field.value ?? "");
  const [isSaving, setIsSaving] = useState(false);
  const toast = useToast();

  const isMissing = field.value === null;

  function startEditing() {
    setDraftValue(field.value ?? "");
    setIsEditing(true);
  }

  function cancelEditing() {
    setIsEditing(false);
  }

  function save() {
    setIsSaving(true);
    updateSummaryField(contractId, field.key, draftValue)
      .then((updated) => {
        onUpdated(updated);
        setIsEditing(false);
        toast.success(`${SUMMARY_FIELD_LABELS[field.key]} updated`);
      })
      .catch((err) => {
        toast.error(
          err instanceof ApiError ? err.message : "Couldn't save that change."
        );
      })
      .finally(() => setIsSaving(false));
  }

  return (
    <div className="rounded-lg border border-neutral-200 p-3">
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wide text-neutral-500">
          {SUMMARY_FIELD_LABELS[field.key]}
        </span>
        {!isEditing && (
          <button
            type="button"
            onClick={startEditing}
            className="shrink-0 text-neutral-400 hover:text-neutral-600"
            aria-label={`Edit ${SUMMARY_FIELD_LABELS[field.key]}`}
          >
            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}
      </div>

      {isEditing ? (
        <div className="mt-2">
          <input
            type="text"
            value={draftValue}
            onChange={(e) => setDraftValue(e.target.value)}
            disabled={isSaving}
            autoFocus
            placeholder="Leave blank to mark as missing"
            className="w-full rounded-md border border-neutral-300 px-2 py-1.5 text-sm focus:border-primary-500 focus:outline-none disabled:opacity-60"
          />
          <div className="mt-2 flex gap-2">
            <Button size="sm" onClick={save} isLoading={isSaving}>
              Save
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={cancelEditing}
              disabled={isSaving}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-1">
          {isMissing ? (
            <span className="inline-flex items-center rounded-full bg-neutral-100 px-2 py-0.5 text-xs font-medium text-neutral-500">
              Missing
            </span>
          ) : (
            <p className="text-sm text-neutral-900">{field.value}</p>
          )}

          {field.pageNumber !== null && (
            <button
              type="button"
              onClick={() => onJumpToSource(field.pageNumber as number)}
              className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary-600 hover:underline"
            >
              <MapPin className="h-3 w-3" aria-hidden="true" />
              View source (page {field.pageNumber})
            </button>
          )}

          {field.editedBy && field.editedAt && (
            <p className="mt-1 text-xs text-neutral-400">
              Edited by {field.editedBy} on {formatEditedAt(field.editedAt)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
