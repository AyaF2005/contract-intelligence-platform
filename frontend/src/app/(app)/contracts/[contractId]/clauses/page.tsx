import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { getContractDetail, ContractNotFoundError } from "@/lib/api/contracts";
import { getStoredClauses } from "@/lib/api/clauses";
import { getMissingClauses } from "@/lib/api/missingClauses";
import { ClauseIntelligenceView } from "@/components/contract/ClauseIntelligenceView";

interface ClausesPageProps {
  params: { contractId: string };
}

export default async function ClausesPage({ params }: ClausesPageProps) {
  const { contractId: id } = params;
  const visitorId = (await cookies()).get("contract-ai-visitor-id")?.value;

  let contract;
  try {
    contract = await getContractDetail(id, visitorId);
  } catch (err) {
    if (err instanceof ContractNotFoundError) {
      notFound();
    }
    throw err;
  }

  const [clauseResult, missingResult] = await Promise.all([
    getStoredClauses(id, undefined, visitorId),
    getMissingClauses(id, visitorId),
  ]);

  return (
    <ClauseIntelligenceView
      contract={contract}
      initialClauses={clauseResult.clauses}
      initialExtractionRan={clauseResult.extractionRan}
      initialMissing={missingResult}
    />
  );
}
