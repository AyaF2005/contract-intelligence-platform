import { cookies } from "next/headers";
import { notFound } from "next/navigation";

import {
  ContractNotFoundError,
  getContractDetail,
} from "@/lib/api/contracts";
import {
  getContractHealthScore,
} from "@/lib/api/health-score";
import {
  HealthScoreView,
} from "@/components/contract/HealthScoreView";

interface HealthScorePageProps {
  params: {
    contractId: string;
  };
}

export default async function HealthScorePage({
  params,
}: HealthScorePageProps) {
  const { contractId: id } = params;
  const visitorId = (await cookies()).get("contract-ai-visitor-id")?.value;

  let contract;

  try {
    contract = await getContractDetail(id, visitorId);
  } catch (error) {
    if (
      error instanceof ContractNotFoundError
    ) {
      notFound();
    }

    throw error;
  }

  const healthScore =
    await getContractHealthScore(id, visitorId);

  return (
    <HealthScoreView
      contract={contract}
      healthScore={healthScore}
    />
  );
}