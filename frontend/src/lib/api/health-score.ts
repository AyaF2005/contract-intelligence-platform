import {
    ApiError,
    get,
  } from "@/lib/api-client";

  import type {
    ContractHealthScore,
    HealthScoreApiResponse,
  } from "@/types/health-score";

  function mapHealthScoreResponse(
    data: HealthScoreApiResponse
  ): ContractHealthScore {
    return {
      contractId: data.contract_id,
      versionId: data.version_id,
      score: data.score,
      rating: data.rating,
      recommendation: data.recommendation,
      breakdown: {
        highRisks: data.breakdown.high_risks,
        mediumRisks:
          data.breakdown.medium_risks,
        lowRisks: data.breakdown.low_risks,
        missingProtections:
          data.breakdown.missing_protections,
        totalDeduction:
          data.breakdown.total_deduction,
        contributors:
          data.breakdown.contributors.map(
            (contributor) => ({
              findingId:
                contributor.finding_id,
              findingType:
                contributor.finding_type,
              category: contributor.category,
              severity: contributor.severity,
              deduction: contributor.deduction,
              explanation:
                contributor.explanation,
              suggestedWording:
                contributor.suggested_wording,
            })
          ),
      },
      history: data.history.map(
        (point) => ({
          runId: point.run_id,
          score: point.score,
          rating: point.rating,
          calculatedAt: point.calculated_at,
        })
      ),
      generatedAt: data.generated_at,
    };
  }

  export async function getContractHealthScore(
    contractId: string,
    visitorId?: string
  ): Promise<ContractHealthScore | null> {
    try {
      const data =
        await get<HealthScoreApiResponse>(
          `/api/contracts/${contractId}/health-score`,
          {
            cache: "no-store",
            ...(visitorId ? { headers: { "X-Visitor-Id": visitorId } } : {}),
          }
        );

      return mapHealthScoreResponse(data);
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 409
      ) {
        return null;
      }

      throw error;
    }
  }