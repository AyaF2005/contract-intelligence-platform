import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { ContractNotFoundError, getContractDetail } from "@/lib/api/contracts";
import { AISummaryView } from "@/components/contract/AISummaryView";

interface AISummaryPageProps {
  params: {
    contractId: string;
  };
}

export default async function AISummaryPage({ params }: AISummaryPageProps) {
  const { contractId: id } = params;
  const visitorId = (await cookies()).get("contract-ai-visitor-id")?.value;

  let contract;
  try {
    contract = await getContractDetail(id, visitorId);
  } catch (error) {
    if (error instanceof ContractNotFoundError) {
      notFound();
    }
    throw error;
  }

  return <AISummaryView contract={contract} />;
}
