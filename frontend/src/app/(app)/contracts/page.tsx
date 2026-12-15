"use client";

import { useEffect, useState, Suspense } from "react";
import Link from "next/link";
import { useRouter, usePathname, useSearchParams } from "next/navigation";
import { UploadCloud } from "lucide-react";
import Card from "@/components/Card";
import EmptyState from "@/components/EmptyState";
import Skeleton from "@/components/Skeleton";
import { get, ApiError } from "@/lib/api-client";
import type {
  ContractListItem,
  ContractListResponse,
  ContractType,
  FilterValuesResponse,
  ContractIntelligenceSummary,
} from "@/types/contract";
import { contractTypeLabel } from "@/types/contract";

import { useContractStatus } from "@/hooks/useContractStatus";
import {
  deleteContract,
  getContractDetail,
  getContractIntelligenceSummaries,
} from "@/lib/api/contracts";
import Modal from "@/components/Modal";
import { Trash2 } from "lucide-react";


const PAGE_SIZE = 20;
const STATUS_LABELS: Record<string, string> = {
  uploaded: "Uploaded",
  processing: "Processing",
  ready: "Ready",
  archived: "Archived",
};

function StatChip({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border border-neutral-200 bg-white px-4 py-3 shadow-sm">
      <p className="text-2xl font-bold text-neutral-900">{value}</p>
      <p className="mt-0.5 text-xs text-neutral-500">{label}</p>
    </div>
  );
}

function ContractsContent() {

    const [contracts, setContracts] = useState<ContractListItem[]>([]);
    const [isLoading, setIsLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [totalItems, setTotalItems] = useState(0);
    const [statusCounts, setStatusCounts] = useState<Record<string, number>>({});
    const [intelligenceById, setIntelligenceById] = useState<Record<string, ContractIntelligenceSummary>>({});
    const router = useRouter();
    const pathname = usePathname();
    const searchParams = useSearchParams();

    const name = searchParams.get("name") ?? "";
    const status = searchParams.get("status") ?? "";
    const contractType = searchParams.get("contract_type") ?? "";
    const sortBy = searchParams.get("sort_by") ?? "uploaded_date";
    const sortOrder = searchParams.get("sort_order") ?? "desc";
    const page = Number(searchParams.get("page") ?? "1");
    const [searchInput, setSearchInput] = useState(name);
    const [filterValues, setFilterValues] = useState<FilterValuesResponse>({ statuses: [], contract_types: [] });

    const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
    const [deleteModalOpen, setDeleteModalOpen] = useState(false);
    const [isDeleting, setIsDeleting] = useState(false);
    const [deleteError, setDeleteError] = useState<string | null>(null);

    const hasActiveFilters = name !== "" || status !== "" || contractType !== "";


    useEffect(() => {
      if (searchInput === name) return;
      const timeoutId = setTimeout(() => {
        updateParams({ name: searchInput });
      }, 400);
      return () => clearTimeout(timeoutId);
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [searchInput]);

    useEffect(() => {
      get<FilterValuesResponse>("/api/contracts/filter-values")
        .then((data) => setFilterValues(data))
        .catch(() => {});
    }, []);

    // Real, unfiltered counts per status for the stats row - independent
    // of whatever filters are currently applied to the table below.
    useEffect(() => {
      if (filterValues.statuses.length === 0) return;
      Promise.all(
        filterValues.statuses.map((s) =>
          get<ContractListResponse>(`/api/contracts/?status=${s}&page=1&page_size=1`)
            .then((data) => [s, data.total_items] as const)
            .catch(() => [s, 0] as const)
        )
      ).then((entries) => setStatusCounts(Object.fromEntries(entries)));
    }, [filterValues.statuses]);

    useEffect(() => {

        setIsLoading(true);
        const params = new URLSearchParams();
        if (name) params.set("name", name);
        if (status) params.set("status", status);
        if (contractType) params.set("contract_type", contractType);
        params.set("sort_by", sortBy);
        params.set("sort_order", sortOrder);
        params.set("page", String(page));
        params.set("page_size", String(PAGE_SIZE));

        get<ContractListResponse>(`/api/contracts/?${params.toString()}`)
        .then((data) => {
            setContracts(data.items);
            setTotalItems(data.total_items);
            setIsLoading(false);

            const readyIds = data.items.filter((c) => c.status === "ready").map((c) => c.id);
            if (readyIds.length > 0) {
              getContractIntelligenceSummaries(readyIds)
                .then((byId) => setIntelligenceById((prev) => ({ ...prev, ...byId })))
                .catch(() => {});
            }
        })
        .catch((err) => {
            setError(err instanceof ApiError ? err.message : "Request failed");
            setIsLoading(false);
        });
    }, [name, status, contractType, sortBy, sortOrder, page]);

    function updateParams(updates: Record<string, string | null>) {
        const params = new URLSearchParams(searchParams.toString());
        Object.entries(updates).forEach(([key, value]) => {
            if (value) {
                params.set(key, value);
            } else {
                params.delete(key);
            }
        });
        if (!("page" in updates)) {
            params.delete("page");
        }
        router.push(`${pathname}?${params.toString()}`);
      }

function toggleContractSelection(contractId: string) {
  setSelectedIds((current) => {
    const next = new Set(current);

    if (next.has(contractId)) {
      next.delete(contractId);
    } else {
      next.add(contractId);
    }

    return next;
  });
}

function toggleSelectAll() {
  setSelectedIds((current) => {
    const next = new Set(current);

    const allSelected =
      contracts.length > 0 &&
      contracts.every((contract) => next.has(contract.id));

    if (allSelected) {
      contracts.forEach((contract) => next.delete(contract.id));
    } else {
      contracts.forEach((contract) => next.add(contract.id));
    }

    return next;
  });
}

async function handleDeleteSelected() {
  setIsDeleting(true);
  setDeleteError(null);

  const deletedIds = new Set<string>();
  const failedIds = new Set<string>();

  for (const contractId of Array.from(selectedIds)) {
    try {
      await deleteContract(contractId);
      deletedIds.add(contractId);
    } catch {
      failedIds.add(contractId);
    }
  }

  setContracts((current) =>
    current.filter((contract) => !deletedIds.has(contract.id))
  );

  setTotalItems((current) =>
    Math.max(0, current - deletedIds.size)
  );

  setSelectedIds(failedIds);
  setIsDeleting(false);

  if (failedIds.size > 0) {
    setDeleteError(
      `${failedIds.size} contract${
        failedIds.size === 1 ? "" : "s"
      } could not be deleted.`
    );
    return;
  }

  setDeleteModalOpen(false);
}

const totalPages = Math.max(1, Math.ceil(totalItems / PAGE_SIZE));

let body;
    if (isLoading) {
        body = (
            <div className="mt-6 flex flex-col gap-3">
                <Skeleton variant="rectangle" className="h-12" />
                <Skeleton variant="rectangle" className="h-12" />
                <Skeleton variant="rectangle" className="h-12" />
            </div>
        );
    } else if (error) {
        body = (
            <div className="mt-6 rounded-lg border border-danger-200 bg-danger-50 px-4 py-3 text-sm text-danger-700">
                Couldn&apos;t load contracts. Please try again later.
            </div>
        );
    } else if (contracts.length === 0 && hasActiveFilters) {
        body = (
            <Card className="mt-6">
                <EmptyState
                    title="No matching contracts"
                    description="Try a different search or clear your filters."
                />
            </Card>
        );
    } else if (contracts.length === 0) {
      body = (
        <Card className="mt-6 border-2 border-dashed border-primary-200 bg-gradient-to-br from-primary-50/40 to-white">
          <div className="flex flex-col items-center px-6 py-10 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-full bg-primary-100 text-primary-600">
              <UploadCloud className="h-7 w-7" aria-hidden="true" />
            </div>
            <h2 className="mt-4 text-xl font-bold text-neutral-900">No Contracts Yet</h2>
            <p className="mt-2 max-w-sm text-sm text-neutral-500">
              Upload your first contract to start AI-powered analysis, risk detection, and health
              scoring.
            </p>
            <Link
              href="/upload"
              className="mt-5 rounded-lg bg-primary-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-primary-700"
            >
              Upload Contract
            </Link>
          </div>
        </Card>
      );
    } else {
      body = (
        <>
          <Card className="mt-6 overflow-x-auto" padding="none">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead className="border-b border-neutral-200 text-xs uppercase tracking-wide text-neutral-500">
                <tr>
                  <th className="w-12 px-4 py-3">
                    <input
                      type="checkbox"
                      checked={
                        contracts.length > 0 &&
                        contracts.every((contract) =>
                          selectedIds.has(contract.id)
                        )
                      }
                      onChange={toggleSelectAll}
                      aria-label="Select all contracts"
                      className="h-4 w-4 rounded border-neutral-300"
                    />
                  </th>

                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Health</th>
                  <th className="px-4 py-3 font-medium">Risk</th>
                  <th className="px-4 py-3 font-medium">Uploaded</th>
                  <th className="px-4 py-3 font-medium">Expires</th>
                  <th className="px-4 py-3 font-medium">Pages</th>
                </tr>
              </thead>
              <tbody>
                {contracts.map((contract) => (
                  <ContractRow
                    key={contract.id}
                    contract={contract}
                    router={router}
                    intelligence={intelligenceById[contract.id]}
                    selected={selectedIds.has(contract.id)}
                    onToggleSelection={toggleContractSelection}
                  />
                ))}
              </tbody>
            </table>
          </Card>

          <div className="mt-4 flex items-center justify-between text-sm text-neutral-600">
            <span>
              Page {page} of {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => updateParams({ page: String(page - 1) })}
                className="rounded-lg border border-neutral-300 px-3 py-1.5 font-medium disabled:cursor-not-allowed disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => updateParams({ page: String(page + 1) })}
                className="rounded-lg border border-neutral-300 px-3 py-1.5 font-medium disabled:cursor-not-allowed disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </>
      );
    }

    return (
    <div className="relative mx-auto w-full max-w-6xl px-6 py-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary-600">
            Document Library
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-neutral-900">Contracts</h1>
          <p className="mt-1 text-sm text-neutral-500">
            Search, organize, and analyze contracts with AI-powered insights.
          </p>
        </div>
        <Link
          href="/upload"
          className="rounded-lg bg-primary-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-primary-700"
        >
          Upload Contract
        </Link>
      </div>

      <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatChip label="Total Contracts" value={totalItems} />
        {filterValues.statuses.map((s) => (
          <StatChip key={s} label={STATUS_LABELS[s] ?? s} value={statusCounts[s] ?? 0} />
        ))}
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <input
          type="text"
          placeholder="Search by name..."
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          className="h-10 flex-1 min-w-[200px] rounded-lg border border-neutral-300 px-3 text-sm focus:border-primary-500 focus:outline-none"
        />
        <select
          value={status}
          onChange={(e) => updateParams({ status: e.target.value })}
          className="h-10 rounded-lg border border-neutral-300 px-3 text-sm focus:border-primary-500 focus:outline-none"
        >
          <option value="">All statuses</option>
          {filterValues.statuses.map((s) => (
            <option key={s} value={s}>
              {s.charAt(0).toUpperCase() + s.slice(1)}
            </option>
          ))}
        </select>
        <select
          value={contractType}
          onChange={(e) => updateParams({ contract_type: e.target.value })}
          className="h-10 rounded-lg border border-neutral-300 px-3 text-sm focus:border-primary-500 focus:outline-none"
        >
          <option value="">All types</option>
          {filterValues.contract_types.map((t) => (
            <option key={t} value={t}>
              {contractTypeLabel(t as ContractType)}
            </option>
          ))}
        </select>
        <select
          value={`${sortBy}:${sortOrder}`}
          onChange={(e) => {
            const [newSortBy, newSortOrder] = e.target.value.split(":");
            updateParams({ sort_by: newSortBy, sort_order: newSortOrder });
          }}
          className="h-10 rounded-lg border border-neutral-300 px-3 text-sm focus:border-primary-500 focus:outline-none"
        >
          <option value="uploaded_date:desc">Newest first</option>
          <option value="uploaded_date:asc">Oldest first</option>
          <option value="name:asc">Name (A-Z)</option>
          <option value="name:desc">Name (Z-A)</option>
          <option value="status:asc">Status (A-Z)</option>
          <option value="status:desc">Status (Z-A)</option>
        </select>
      </div>

      {selectedIds.size > 0 && (
        <div className="mt-4 flex items-center justify-between rounded-lg border border-neutral-200 bg-white px-4 py-3">
          <span className="text-sm text-neutral-600">
            {selectedIds.size} contract
            {selectedIds.size === 1 ? "" : "s"} selected
          </span>

          <button
            type="button"
            onClick={() => {
              setDeleteError(null);
              setDeleteModalOpen(true);
            }}
            className="inline-flex items-center gap-2 rounded-md border border-danger-200 bg-danger-50 px-3 py-2 text-sm font-medium text-danger-700 hover:bg-danger-100"
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
            Delete Selected
          </button>
        </div>
      )}
      {body}
      <Modal
        isOpen={deleteModalOpen}
        onClose={() => {
          if (!isDeleting) {
            setDeleteModalOpen(false);
            setDeleteError(null);
          }
        }}
        title={
          selectedIds.size === 1
            ? "Delete contract?"
            : `Delete ${selectedIds.size} contracts?`
        }
      >
        <p className="text-sm text-neutral-600">
          {selectedIds.size === 1
            ? "This contract and all of its related data will be permanently deleted."
            : `These ${selectedIds.size} contracts and all of their related data will be permanently deleted.`}
          {" "}This action cannot be undone.
        </p>

        {deleteError && (
          <p className="mt-3 text-sm text-danger-700">
            {deleteError}
          </p>
        )}

        <div className="mt-6 flex justify-end gap-3">
          <button
            type="button"
            disabled={isDeleting}
            onClick={() => {
              setDeleteModalOpen(false);
              setDeleteError(null);
            }}
            className="rounded-md bg-neutral-100 px-4 py-2 text-sm font-medium text-neutral-900 hover:bg-neutral-200 disabled:opacity-50"
          >
            Cancel
          </button>

          <button
            type="button"
            disabled={isDeleting}
            onClick={handleDeleteSelected}
            className="rounded-md bg-danger-600 px-4 py-2 text-sm font-medium text-white hover:bg-danger-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isDeleting
              ? "Deleting..."
              : selectedIds.size === 1
                ? "Delete Contract"
                : `Delete ${selectedIds.size} Contracts`}
          </button>
        </div>
      </Modal>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
    const styles: Record<string, string> = {
        uploaded: "bg-neutral-100 text-neutral-700",
        processing: "bg-warning-100 text-warning-700",
        ready: "bg-success-100 text-success-700",
        archived: "bg-neutral-100 text-neutral-500",
        failed: "bg-danger-100 text-danger-700",
    };

  return (
    <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${styles[status] ?? styles.uploaded}`}>
      {status}
    </span>
  );
}

interface ContractRowProps {
  contract: ContractListItem;
  router: ReturnType<typeof useRouter>;
  intelligence?: ContractIntelligenceSummary;
  selected: boolean;
  onToggleSelection: (contractId: string) => void;
}

function healthTone(score: number): string {
  if (score >= 90) return "text-success-700 bg-success-50";
  if (score >= 70) return "text-warning-700 bg-warning-50";
  return "text-danger-700 bg-danger-50";
}

const RISK_STYLES: Record<string, string> = {
  low: "bg-success-50 text-success-700",
  medium: "bg-warning-50 text-warning-700",
  high: "bg-danger-50 text-danger-700",
};

function ExpiryCell({ expiryDate, expiryDays }: { expiryDate: string | null; expiryDays: number | null }) {
  if (!expiryDate || expiryDays === null) {
    return <span className="text-neutral-400">—</span>;
  }
  const dateLabel = new Date(expiryDate).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
  const isExpired = expiryDays < 0;
  return (
    <div>
      <p className="text-neutral-700">{dateLabel}</p>
      <p className={`text-xs ${isExpired ? "text-danger-600" : "text-neutral-500"}`}>
        {isExpired ? `Expired ${Math.abs(expiryDays)} days ago` : `Expires in ${expiryDays} days`}
      </p>
    </div>
  );
}

function ContractRow({
  contract: initialContract,
  router,
  intelligence,
  selected,
  onToggleSelection,
}: ContractRowProps) {
  const [contract, setContract] = useState<ContractListItem>(initialContract);

  const canChange = contract.status === "uploaded" || contract.status === "processing";
  const { jobStatus } = useContractStatus(canChange ? contract.id : null, null);

  useEffect(() => {
    if (!jobStatus) return;
    const isTerminal = jobStatus.status === "succeeded" || jobStatus.status === "failed";
    if (!isTerminal) return;

    getContractDetail(contract.id)
      .then((fresh) => {
        setContract({
          id: fresh.id,
          name: fresh.name,
          status: fresh.status,
          page_count: fresh.pageCount,
          uploaded_at: fresh.uploadDate,
          error_message: fresh.errorMessage,
          contract_type: fresh.contractType,
          version_number: fresh.versionNumber,
          version_count: fresh.versions.length,
        });
      })
      .catch((err) => {
        console.error(`Failed to refresh contract ${contract.id}:`, err);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobStatus?.status]);

  return (
    <tr
      key={contract.id}
      onClick={() => router.push(`/contracts/${contract.id}`)}
      className="cursor-pointer border-b border-neutral-100 last:border-0 hover:bg-neutral-50"
    >
      <td
        className="w-12 px-4 py-3"
        onClick={(event) => event.stopPropagation()}
      >
        <input
          type="checkbox"
          checked={selected}
          onChange={() => onToggleSelection(contract.id)}
          onClick={(event) => event.stopPropagation()}
          aria-label={`Select ${contract.name}`}
          className="h-4 w-4 rounded border-neutral-300"
        />
      </td>
      <td className="px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={`/contracts/${contract.id}`}
            className="font-medium text-primary-600 hover:underline"
          >
            {contract.name}
          </Link>
          {contract.version_count > 1 && (
            <span
              className="rounded-full bg-neutral-100 px-2 py-0.5 text-xs font-medium text-neutral-600"
              title={`${contract.version_count} versions, showing version ${contract.version_number}`}
            >
              v{contract.version_number} of {contract.version_count}
            </span>
          )}
        </div>
        <p className="mt-0.5 text-xs text-neutral-400">
          {contract.contract_type ? contractTypeLabel(contract.contract_type) : "Unclassified"}
        </p>
      </td>
      <td className="px-4 py-3">
        <div className="max-w-xs">
          <StatusBadge
            status={contract.error_message ? "failed" : contract.status}
          />
          {contract.error_message && (
            <p className="mt-1 text-xs text-danger-700">
              {contract.error_message}
            </p>
          )}
        </div>
      </td>
      <td className="px-4 py-3">
        {intelligence?.healthScore != null ? (
          <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${healthTone(intelligence.healthScore)}`}>
            {intelligence.healthScore}
          </span>
        ) : (
          <span className="text-neutral-400">—</span>
        )}
      </td>
      <td className="whitespace-nowrap px-4 py-3">
        {intelligence?.riskLevel ? (
          <span
            className={`inline-block whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium capitalize ${RISK_STYLES[intelligence.riskLevel]}`}
          >
            {intelligence.riskLevel} Risk
          </span>
        ) : (
          <span className="text-neutral-400">—</span>
        )}
      </td>
      <td className="px-4 py-3 text-neutral-600">
        {contract.uploaded_at
          ? new Date(contract.uploaded_at).toLocaleDateString()
          : "—"}
      </td>
      <td className="px-4 py-3 text-sm">
        <ExpiryCell
          expiryDate={intelligence?.expiryDate ?? null}
          expiryDays={intelligence?.expiryDays ?? null}
        />
      </td>
      <td className="px-4 py-3 text-neutral-600">
        {contract.page_count ?? "—"}
      </td>
    </tr>
  );
}
  
export default function ContractsPage() {
  return (
    <Suspense fallback={<div className="mx-auto w-full max-w-5xl px-6 py-8">Loading...</div>}>
      <ContractsContent />
    </Suspense>
  );
}
