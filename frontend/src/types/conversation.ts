export interface ConversationSummaryApiResponse {
  id: string;
  contract_id: string | null;
  contract_name: string | null;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationListApiResponse {
  items: ConversationSummaryApiResponse[];
  page: number;
  page_size: number;
  total_items: number;
}

export interface CitationApiResponse {
  target_type: string;
  target_id: string;
  page_number: number | null;
}

export type AnswerMode = "grounded" | "general" | "counted";

export interface MessageApiResponse {
  id: string;
  sender_type: "user" | "ai";
  text: string;
  citations: CitationApiResponse[];
  answer_mode: AnswerMode | null;
  created_at: string;
}

export interface ConversationApiResponse {
  id: string;
  contract_id: string | null;
  messages: MessageApiResponse[];
  created_at: string;
  updated_at: string;
}

/** One past thread as it appears in the list, without its messages. */
export interface ConversationSummary {
  id: string;
  // null on a thread asked across every contract
  contractId: string | null;
  // null only if the contract was deleted out from under the thread
  contractName: string | null;
  // the question the thread opened with
  title: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface Citation {
  targetType: string;
  targetId: string;
  pageNumber: number | null;
}

export interface ConversationMessage {
  id: string;
  senderType: "user" | "ai";
  text: string;
  citations: Citation[];
  // only on an answer, and absent on any stored before answers had a mode
  answerMode: AnswerMode | null;
  createdAt: string;
}

export interface Conversation {
  id: string;
  contractId: string | null;
  messages: ConversationMessage[];
  createdAt: string;
  updatedAt: string;
}
