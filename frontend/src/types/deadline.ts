export type ContractDateType =
  | "start"
  | "end"
  | "renewal"
  | "notice";

export type DeadlineUrgency =
  | "overdue"
  | "due_this_week"
  | "next_30_days"
  | "later"
  | "needs_review";

export interface ContractDateItem {
  dateType: ContractDateType;
  found: boolean;
  value: string | null;
  date: string | null;
  derived: boolean;
  needsReview: boolean;
  pageNumber: number | null;
}

export interface DeadlineItem {
  contractId: string;
  contractName: string;
  dateType: Exclude<ContractDateType, "start">;
  value: string | null;
  date: string | null;
  derived: boolean;
  needsReview: boolean;
  daysRemaining: number | null;
  pageNumber: number | null;
  urgency: DeadlineUrgency;
  reminderFlag: boolean;
}

export interface DeadlinesResponse {
  items: DeadlineItem[];
}