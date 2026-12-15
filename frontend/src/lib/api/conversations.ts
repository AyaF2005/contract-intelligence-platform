import { del, get } from "@/lib/api-client";
import type {
  Conversation,
  ConversationApiResponse,
  ConversationListApiResponse,
  ConversationMessage,
  ConversationSummary,
  ConversationSummaryApiResponse,
  MessageApiResponse,
} from "@/types/conversation";

function mapSummary(data: ConversationSummaryApiResponse): ConversationSummary {
  return {
    id: data.id,
    contractId: data.contract_id,
    contractName: data.contract_name,
    title: data.title,
    createdAt: data.created_at,
    updatedAt: data.updated_at,
  };
}

function mapMessage(data: MessageApiResponse): ConversationMessage {
  return {
    id: data.id,
    senderType: data.sender_type,
    text: data.text,
    citations: data.citations.map((citation) => ({
      targetType: citation.target_type,
      targetId: citation.target_id,
      pageNumber: citation.page_number,
    })),
    answerMode: data.answer_mode,
    createdAt: data.created_at,
  };
}

/** Past threads across the organization, most recently used first. */
export async function getConversations(pageSize = 20): Promise<ConversationSummary[]> {
  const data = await get<ConversationListApiResponse>(
    `/api/contracts/conversations?page_size=${pageSize}`
  );
  return data.items.map(mapSummary);
}

/** One thread with everything said in it, in order. */
export async function getConversation(conversationId: string): Promise<Conversation> {
  const data = await get<ConversationApiResponse>(
    `/api/contracts/conversations/${conversationId}`
  );
  return {
    id: data.id,
    contractId: data.contract_id,
    messages: data.messages.map(mapMessage),
    createdAt: data.created_at,
    updatedAt: data.updated_at,
  };
}

export function deleteConversation(conversationId: string): Promise<void> {
  return del(`/api/contracts/conversations/${conversationId}`);
}
