"""
Answers a question about one contract, or about every contract in the
organization. The passages most relevant to it are retrieved first and handed to
the model, which either answers from them and cites them, or says so and answers
from general knowledge instead. Which of the two it did comes back as the
answer's mode, so a caller never has to guess whether a fact came from a
contract.

Retrieval is built for recall and then narrowed for precision. A vector search
and a full-text search each find passages the other misses, so both run and
their results are pooled; a reranker then reads the question against each
candidate and keeps the ones that actually answer it.

Across every contract that pooling runs in two stages -- a cheap wide pass over
scores alone to find which contracts are worth reading, then the real search
inside only those -- because a single ranked list lets one contract crowd out
every other, and reading every contract closely would not scale.

Questions belong to a conversation, so a follow-up is read against the messages
before it instead of on its own. Each answer is stored with the chunks it cited.
"""

import logging
import re
from collections.abc import Sequence

from app.core.openai_client import get_completion
from app.data_access.chunks import (
    hybrid_search_chunks,
    score_versions_by_vector,
    search_chunks_by_vector,
)
from app.data_access.contracts import (
    get_contracts_with_current_versions,
)
from app.data_access.conversations import (
    build_message,
    get_conversation,
    get_messages,
    save_exchange,
    start_conversation,
)
from app.documents.enums import (
    AnswerMode,
    CitationTargetType,
    ProcessingStatus,
    SenderType,
)
from app.documents.shapes import Citation, ConversationDocument, MessageDocument
from app.schemas.ask import AskResponse, Passage, WrittenAnswer
from app.services.embedding import embed_text
from app.services.portfolio import answer_across_contracts
from app.services.reranking import rerank

logger = logging.getLogger(__name__)

# what the model is given, after reranking has narrowed the candidates
TOP_K = 8
TOP_K_ACROSS = 12

# how many candidates each search contributes before reranking
CANDIDATES = 20
PER_CONTRACT_CANDIDATES = 6

# The wide pass reads scores without text, so it can afford to look at far more
# chunks than anything that has to be read. It exists to rank contracts, not
# passages.
SHORTLIST_SCAN = 300

# Every contract scoring within this of the closest one is worth reading, so a
# question that genuinely touches a dozen contracts gets a dozen, and one that
# touches two gets two. The cap is a cost limit, not a judgement.
SHORTLIST_BAND = 0.12
MAX_SHORTLIST = 12

# Retrieval no longer gates answering. Whatever it finds is handed over however
# it scores and the model decides whether it answers the question, because a
# weak score costs a little prompt where refusing outright cost the answer.
NOTHING_RETRIEVED_MESSAGE = "Nothing in this contract came back for that question."

# six exchanges: enough for a follow-up to make sense without sending the whole
# thread back every time
HISTORY_MESSAGES = 12

# "and for cause?" retrieves nothing on its own, so the questions just before
# it are searched with it
RETRIEVAL_HISTORY_QUESTIONS = 2

CITATION = re.compile(r"\[(\d+)\]")

ANSWER_SYSTEM_PROMPT = """You answer questions about a contract for the person reviewing it.

You are given numbered passages retrieved from that contract. They are the only part of it you
can see, and they may have nothing to do with the question.

Answer every question. Decide which of these two you are doing and report it as the mode:

- "grounded" -- the passages answer the question. Answer from them in two or three sentences,
  cite every one you used by its number like [1], and quote the contract's own wording for
  anything that decides the answer.
- "general" -- the passages do not answer the question. Answer it anyway, briefly and plainly,
  from what you know. Cite nothing. State nothing as a term of this contract. Open by saying it
  is not in what was retrieved only when the question was about this contract; a question that
  was never about it just gets its answer.

You are shown a handful of retrieved passages, never the reader's contracts themselves. So you do
not know what they hold, how many there are, or what any contract not quoted here says. Never say
which contracts exist, which is longest, riskiest, has the most clauses, or how they compare, and
never pick one out as an example. Asked anything of that kind, say plainly that you cannot tell it
from what was retrieved. Guessing it is worse than not answering, because the reader cannot see
that you guessed.

Never mix the two. Every fact in a grounded answer comes from the passages; no fact in a general
answer does.

Passages may come from more than one contract. Where they do, name the contract a fact came from,
and never carry a term from one contract over to another.

Answer directly and stop. Lead with the answer itself. No preamble, no restating the question, no
summing up at the end, no offers of further help. Plain words, short sentences, nothing padded.

Earlier messages tell you what a follow-up refers to. They are not a source of facts.

Return only valid JSON in this exact structure:

{"mode": "grounded", "answer": "..."}"""


class ContractNotReadyError(Exception):
    """The contract has no version yet, or that version hasn't finished processing."""


class ConversationNotFoundError(Exception):
    """No conversation with that id on this contract, in this organization."""


def ask_contract(
    organization_id: str,
    contract_id: str | None,
    question: str,
    conversation_id: str | None = None,
) -> AskResponse:
    """Answers about one contract, or about every contract when given none."""
    searchable = readable_versions(organization_id, contract_id)
    if not searchable:
        raise ContractNotReadyError

    conversation, history = resolve_thread(organization_id, contract_id, conversation_id)
    asked = build_message(conversation, SenderType.USER, question, len(history))

    # only asked across contracts, where a question can be about the set of them
    # rather than about what one says
    counted = answer_across_contracts(organization_id, question) if contract_id is None else None
    if counted is not None:
        replied = build_message(
            conversation,
            SenderType.AI,
            counted.answer,
            asked.sequence + 1,
            answer_mode=AnswerMode.COUNTED,
        )
        save_exchange(conversation, [asked, replied])
        return AskResponse(
            conversation_id=conversation.id,
            passages=[],
            answer=counted.answer,
            answer_mode=AnswerMode.COUNTED,
        )

    rows = retrieve(organization_id, searchable, question, history)

    named = {version_id: name for version_id, (_, name) in searchable.items()}
    contracts = {version_id: cid for version_id, (cid, _) in searchable.items()}
    passages = [
        Passage(
            chunk_id=row["id"],
            text=row["text"],
            page_number=row.get("pageNumber"),
            score=row["score"],
            contract_id=contracts.get(row.get("versionId")),
            contract_name=named.get(row.get("versionId")),
        )
        for row in rows
    ]
    written = write_answer(question, passages, history[-HISTORY_MESSAGES:])

    # an unreachable model still leaves the question in the thread, with no reply
    replies = []
    if written is not None:
        replies.append(
            build_message(
                conversation,
                SenderType.AI,
                written.answer,
                asked.sequence + 1,
                citations_for(written, passages),
                written.mode,
            )
        )
    save_exchange(conversation, [asked, *replies])

    return AskResponse(
        conversation_id=conversation.id,
        passages=passages,
        answer=written.answer if written else None,
        answer_mode=written.mode if written else None,
        message=None if passages else NOTHING_RETRIEVED_MESSAGE,
    )


def readable_versions(
    organization_id: str, contract_id: str | None
) -> dict[str, tuple[str, str]]:
    """
    The versions a question may be answered from, as version id -> (contract id, name).

    Only the current version of each contract, so a superseded one can never
    answer for the contract that replaced it, and only versions that finished
    processing, because the rest have no chunks to search.
    """
    contracts, current = get_contracts_with_current_versions(organization_id)
    if contract_id is not None:
        contracts = [contract for contract in contracts if contract["id"] == contract_id]

    readable = {}
    for contract in contracts:
        version = current.get(contract["id"])
        if version and version.get("processingStatus") == ProcessingStatus.DONE.value:
            readable[version["id"]] = (contract["id"], contract["name"])
    return readable


def resolve_thread(
    organization_id: str, contract_id: str | None, conversation_id: str | None
) -> tuple[ConversationDocument, list[MessageDocument]]:
    if conversation_id is None:
        return start_conversation(organization_id, contract_id), []

    conversation = get_conversation(organization_id, conversation_id)
    # a thread asked about another contract, or about all of them, would answer
    # from the wrong place
    if conversation is None or conversation.contract_id != contract_id:
        raise ConversationNotFoundError
    return conversation, get_messages(organization_id, conversation_id)


def retrieve(
    organization_id: str,
    versions: dict[str, tuple[str, str]],
    question: str,
    history: Sequence[MessageDocument],
) -> list[dict]:
    """
    The passages to answer from, searched for twice.

    A follow-up like "and for cause?" only finds anything with the earlier
    questions behind it, while a change of subject only finds anything without
    them. Both searches run and the best scoring passages win.
    """
    searches = [question]
    with_history = search_text(question, history)
    if with_history != question:
        searches.append(with_history)

    single = len(versions) == 1
    limit = TOP_K if single else TOP_K_ACROSS

    pooled: dict[str, dict] = {}
    for text in searches:
        embedding = embed_text(text)
        read = (
            list(versions)
            if single
            else shortlist_versions(organization_id, list(versions), embedding)
        )
        depth = CANDIDATES if single else PER_CONTRACT_CANDIDATES
        for version_id in read:
            for row in candidates_in(organization_id, version_id, embedding, text, depth):
                if row["id"] not in pooled or row["score"] > pooled[row["id"]]["score"]:
                    pooled[row["id"]] = row

    # the question itself is what an answer has to satisfy, not the thread behind it
    ordered = sorted(pooled.values(), key=lambda row: row["score"], reverse=True)
    return rerank(question, ordered, limit)


def candidates_in(
    organization_id: str, version_id: str, embedding: list[float], text: str, depth: int
) -> list[dict]:
    """Everything worth considering from one version, by meaning and by wording."""
    rows = search_chunks_by_vector(organization_id, version_id, embedding, top_k=depth)
    rows.extend(hybrid_search_chunks(organization_id, version_id, embedding, text, top_k=depth))
    return rows


def shortlist_versions(
    organization_id: str, version_ids: list[str], embedding: list[float]
) -> list[str]:
    """
    The contracts close enough to the question to be worth reading properly.

    Scored on their best chunk, so a contract is judged on how well it matches
    rather than on how many chunks it happens to have.
    """
    scored = score_versions_by_vector(
        organization_id, version_ids, embedding, scan=SHORTLIST_SCAN
    )
    if not scored:
        return version_ids[:MAX_SHORTLIST]

    best: dict[str, float] = {}
    for row in scored:
        version_id = row["versionId"]
        if row["score"] > best.get(version_id, -1.0):
            best[version_id] = row["score"]

    ranked = sorted(best.items(), key=lambda pair: pair[1], reverse=True)
    cutoff = ranked[0][1] - SHORTLIST_BAND
    return [version_id for version_id, score in ranked if score >= cutoff][:MAX_SHORTLIST]


def search_text(question: str, history: Sequence[MessageDocument]) -> str:
    """The question with the recent ones behind it, so a follow-up makes sense alone."""
    asked = [message.text for message in history if message.sender_type == SenderType.USER]
    return "\n".join([*asked[-RETRIEVAL_HISTORY_QUESTIONS:], question])


def write_answer(
    question: str, passages: list[Passage], history: Sequence[MessageDocument] = ()
) -> WrittenAnswer | None:
    """The model's answer and how to read it, or None if it could not be reached."""
    try:
        raw = get_completion(build_prompt(question, passages, history), ANSWER_SYSTEM_PROMPT)
        return WrittenAnswer.model_validate_json(raw.strip())
    except Exception:
        # the passages are still worth showing, so a model outage or a reply that
        # will not parse degrades the answer rather than failing the request
        logger.exception("could not write an answer")
        return None


def build_prompt(
    question: str, passages: list[Passage], history: Sequence[MessageDocument] = ()
) -> str:
    numbered = "\n\n".join(
        f"[{number}]{_source(passage)}\n{passage.text}"
        for number, passage in enumerate(passages, start=1)
    )
    parts = []
    if history:
        spoken = "\n\n".join(f"{_speaker(message)}: {message.text}" for message in history)
        parts.append(f"Earlier in this conversation:\n\n{spoken}")
    parts.append(
        f"Passages from the contract:\n\n{numbered}"
        if passages
        else "Passages from the contract:\n\nNothing was retrieved for this question."
    )
    parts.append(f"Question: {question}")
    return "\n\n".join(parts)


def citations_for(written: WrittenAnswer | None, passages: list[Passage]) -> list[Citation]:
    """The passages a grounded answer's [n] markers point at, in the order it cites them."""
    # a general answer took no fact from the passages, so a marker left in one
    # cites nothing
    if written is None or written.mode is not AnswerMode.GROUNDED:
        return []

    citations: list[Citation] = []
    seen = set()
    for number in CITATION.findall(written.answer):
        index = int(number) - 1
        if not 0 <= index < len(passages):
            continue
        passage = passages[index]
        if passage.chunk_id in seen:
            continue
        seen.add(passage.chunk_id)
        citations.append(
            Citation(
                target_type=CitationTargetType.CHUNK,
                target_id=passage.chunk_id,
                page_number=passage.page_number,
            )
        )
    return citations


def _speaker(message: MessageDocument) -> str:
    return "Question" if message.sender_type == SenderType.USER else "Answer"


def _source(passage: Passage) -> str:
    """Where a passage came from, named so an answer can say which contract."""
    parts = [part for part in (passage.contract_name, _page_label(passage)) if part]
    return f" ({', '.join(parts)})" if parts else ""


def _page_label(passage: Passage) -> str:
    return f"page {passage.page_number}" if passage.page_number else ""
