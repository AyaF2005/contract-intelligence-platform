"use client";

import { useState } from "react";
import { updateContractType } from "@/lib/api/contracts";
import { useToast } from "@/components/ToastProvider";
import { ApiError } from "@/lib/api-client";
import {
  CONTRACT_TYPE_OPTIONS,
  contractTypeLabel,
  type ContractType,
  type ContractTypeSource,
} from "@/types/contract";

interface ContractTypeEditorProps {
  contractId: string;
  contractType: ContractType | null;
  contractTypeSource: ContractTypeSource | null;
}

export function ContractTypeEditor({
  contractId,
  contractType,
  contractTypeSource,
}: ContractTypeEditorProps) {
  const [type, setType] = useState<ContractType | null>(contractType);
  const [source, setSource] = useState<ContractTypeSource | null>(contractTypeSource);
  const [isSaving, setIsSaving] = useState(false);
  const toast = useToast();

  function handleChange(event: React.ChangeEvent<HTMLSelectElement>) {
    const nextType = event.target.value as ContractType;
    const previousType = type;
    const previousSource = source;

    // update optimistically, the request below is the source of truth
    setType(nextType);
    setSource("manual");
    setIsSaving(true);

    updateContractType(contractId, nextType)
      .then((result) => {
        setType(result.contract_type);
        setSource(result.contract_type_source);
        toast.success(`Contract type set to ${contractTypeLabel(result.contract_type)}`);
      })
      .catch((err) => {
        setType(previousType);
        setSource(previousSource);
        toast.error(
          err instanceof ApiError ? err.message : "Couldn't update the contract type."
        );
      })
      .finally(() => setIsSaving(false));
  }

  return (
    <div>
      <dt className="text-neutral-500">Contract type</dt>
      <dd className="mt-1 flex items-center gap-2">
        <select
          value={type ?? ""}
          onChange={handleChange}
          disabled={isSaving}
          aria-label="Contract type"
          className="h-8 rounded-md border border-neutral-300 bg-white px-2 text-sm text-neutral-900 focus:border-primary-500 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        >
          {type === null && (
            <option value="" disabled>
              Unclassified
            </option>
          )}
          {CONTRACT_TYPE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        {source && (
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${
              source === "manual"
                ? "bg-primary-100 text-primary-700"
                : "bg-neutral-100 text-neutral-600"
            }`}
            title={
              source === "manual"
                ? "Manually corrected"
                : "Detected automatically by AI"
            }
          >
            {source === "manual" ? "Manually set" : "AI-detected"}
          </span>
        )}
      </dd>
    </div>
  );
}
