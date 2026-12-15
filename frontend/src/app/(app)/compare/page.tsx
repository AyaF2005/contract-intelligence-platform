import { ContractComparisonView } from "@/components/compare/ContractComparisonView";
import { APP_NAME } from "@/lib/site-config";

export default function ComparePage({
  searchParams,
}: {
  // set when the reader came from a contract page, so its versions are ready to compare
  searchParams?: { contract?: string };
}) {
  return (
    <div className="mx-auto w-full max-w-5xl px-6 py-8">
      <header>
        <h1 className="text-lg font-bold text-neutral-900">Compare</h1>
        <p className="mt-1 text-sm text-neutral-500">
          Compare a contract with its own earlier version, or two contracts against
          each other. {APP_NAME} lines up their clauses so you can see what changed,
          what was dropped and what is new.
        </p>
      </header>

      <div className="mt-6">
        <ContractComparisonView initialContractId={searchParams?.contract} />
      </div>
    </div>
  );
}
