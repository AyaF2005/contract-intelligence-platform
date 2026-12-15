import { cookies } from "next/headers";
import { notFound } from "next/navigation";
import { getContractDetail, ContractNotFoundError } from "@/lib/api/contracts";
import { getApprovalReview } from "@/lib/api/approval-review";
import { ApprovalReviewView } from "@/components/contract/ApprovalReviewView";

interface ApprovalReviewPageProps {
  params: { contractId: string };
}

export default async function ApprovalReviewPage({ params }: ApprovalReviewPageProps) {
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
  const review = await getApprovalReview(id, visitorId);
  return <ApprovalReviewView contract={contract} review={review} />;
}
