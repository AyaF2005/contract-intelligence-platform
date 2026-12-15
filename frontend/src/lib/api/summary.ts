import type {
  ContractSummary,
  FieldEditHistoryApiResponse,
  FieldEditLogEntry,
  SummaryApiResponse,
  SummaryField,
  SummaryFieldApiResponse,
  SummaryFieldKey,
} from "@/types/contract";
import { get, patch, post, ApiError } from "@/lib/api-client";

function mapField(field: SummaryFieldApiResponse): SummaryField {
  return {
    key: field.key,
    value: field.value,
    pageNumber: field.page_number,
    editedBy: field.edited_by,
    editedAt: field.edited_at,
  };
}

function mapSummary(data: SummaryApiResponse): ContractSummary {
  return {
    summaryText: data.summary_text,
    fields: data.fields.map(mapField),
    generatedAt: data.generated_at,
  };
}

/**
 * Fetch the currently stored summary. Returns null when none has been
 * generated yet (backend 404) -- the caller treats that as "still
 * generating" or "not started", not as an error.
 */
export async function getContractSummary(
  contractId: string
): Promise<ContractSummary | null> {
  try {
    const data = await get<SummaryApiResponse>(
      `/api/contracts/${contractId}/summary`,
      { cache: "no-store" }
    );
    return mapSummary(data);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

/** Trigger (re)generation of the summary and extracted fields. */
export async function generateContractSummary(
  contractId: string
): Promise<ContractSummary> {
  const data = await post<SummaryApiResponse>(
    `/api/contracts/${contractId}/summary`,
    {}
  );
  return mapSummary(data);
}

/** Manually correct one field's value. An empty string clears it back to "missing". */
export async function updateSummaryField(
  contractId: string,
  fieldKey: SummaryFieldKey,
  value: string
): Promise<SummaryField> {
  const data = await patch<SummaryFieldApiResponse>(
    `/api/contracts/${contractId}/summary/fields/${fieldKey}`,
    { value }
  );
  return mapField(data);
}

/** The full edit audit trail for one field, oldest first. */
export async function getFieldEditHistory(
  contractId: string,
  fieldKey: SummaryFieldKey
): Promise<FieldEditLogEntry[]> {
  const data = await get<FieldEditHistoryApiResponse>(
    `/api/contracts/${contractId}/summary/fields/${fieldKey}/history`
  );
  return data.edits.map((edit) => ({
    previousValue: edit.previous_value,
    newValue: edit.new_value,
    editedBy: edit.edited_by,
    editedAt: edit.edited_at,
  }));
}
