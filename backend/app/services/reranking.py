"""
Reorders retrieved chunks by how well each one answers the question.

Retrieval is built for recall: a vector search and a full-text search each find
candidates the other misses, and both rank on a rough signal. A cross-encoder
reads the question and a chunk together and scores that pair directly, which is
a far better judge of relevance than the distance between two embeddings.

The model is small and runs locally. If it cannot be loaded the caller keeps the
order retrieval gave it, so reranking improves an answer but is never required
for one.
"""

import logging
from functools import lru_cache
from typing import Any

logger = logging.getLogger(__name__)

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"

# scoring is linear in the number of candidates, and the answer is waiting on it
MAX_CANDIDATES = 40


@lru_cache
def _model():
    """Loaded once per process, like the embedding model."""
    from sentence_transformers import CrossEncoder

    return CrossEncoder(MODEL_NAME)


def rerank(question: str, rows: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """
    The top_k rows that best answer the question, best first.

    Rows keep their retrieval score untouched; the ordering is what changes.
    """
    if len(rows) <= 1:
        return rows[:top_k]

    candidates = rows[:MAX_CANDIDATES]
    try:
        scores = _model().predict([(question, row["text"]) for row in candidates])
    except Exception:
        # an answer from well-retrieved passages in a rougher order still beats
        # no answer, so a missing model degrades the ranking and nothing else
        logger.exception("could not rerank, keeping the retrieved order")
        return rows[:top_k]

    ranked = sorted(zip(candidates, scores, strict=True), key=lambda pair: pair[1], reverse=True)
    return [row for row, _ in ranked[:top_k]]
