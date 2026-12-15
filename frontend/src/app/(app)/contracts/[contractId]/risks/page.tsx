import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { getContractDetail, ContractNotFoundError } from "@/lib/api/contracts";
import { getRiskFindings, getRiskAuditLog } from "@/lib/api/risks";
import { RiskDetectionView } from "@/components/contract/RiskDetectionView";

interface RiskDetectionPageProps {
  params: { contractId: string };
  searchParams: { finding?: string };
}
export default async function RiskDetectionPage({ params, searchParams }: RiskDetectionPageProps) {
  const { contractId: id } = params;
  const initialFindingId = searchParams.finding;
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

  const findings = await getRiskFindings(id, visitorId);
  const auditEntries = await getRiskAuditLog(id, visitorId);
  return (
    <RiskDetectionView
      contract={contract}
      findings={findings}
      auditEntries={auditEntries}
      initialFindingId={initialFindingId}
    />
  );
}

