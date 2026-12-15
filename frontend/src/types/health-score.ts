import type {
    RiskSeverity,
  } from "@/types/contract";

  export type HealthScoreRating =
    | "excellent"
    | "good"
    | "concerning"
    | "critical";

  export type HealthScoreFindingType =
    | "risky_language"
    | "unfair_language"
    | "missing_clause"
    | "missing_protection";

  export interface HealthScoreContributorApiResponse {
    finding_id: string;
    finding_type: HealthScoreFindingType;
    category: string;
    severity: RiskSeverity;
    deduction: number;
    explanation: string;
    suggested_wording: string | null;
  }

  export interface HealthScoreBreakdownApiResponse {
    high_risks: number;
    medium_risks: number;
    low_risks: number;
    missing_protections: number;
    total_deduction: number;
    contributors: HealthScoreContributorApiResponse[];
  }

  export interface HealthScoreHistoryPointApiResponse {
    run_id: string;
    score: number;
    rating: HealthScoreRating;
    calculated_at: string;
  }

  export interface HealthScoreApiResponse {
    contract_id: string;
    version_id: string;
    score: number;
    rating: HealthScoreRating;
    recommendation: string;
    breakdown: HealthScoreBreakdownApiResponse;
    history: HealthScoreHistoryPointApiResponse[];
    generated_at: string;
  }

  export interface HealthScoreContributor {
    findingId: string;
    findingType: HealthScoreFindingType;
    category: string;
    severity: RiskSeverity;
    deduction: number;
    explanation: string;
    suggestedWording: string | null;
  }

  export interface HealthScoreBreakdown {
    highRisks: number;
    mediumRisks: number;
    lowRisks: number;
    missingProtections: number;
    totalDeduction: number;
    contributors: HealthScoreContributor[];
  }

  export interface HealthScoreHistoryPoint {
    runId: string;
    score: number;
    rating: HealthScoreRating;
    calculatedAt: string;
  }

  export interface ContractHealthScore {
    contractId: string;
    versionId: string;
    score: number;
    rating: HealthScoreRating;
    recommendation: string;
    breakdown: HealthScoreBreakdown;
    history: HealthScoreHistoryPoint[];
    generatedAt: string;
  }