import re
from typing import Any

from azure.cosmos import exceptions

from app.core.cosmos import get_chunks_container
from app.documents.enums import DocumentType


def get_chunks_for_version(
    organization_id: str,
    version_id: str,
) -> list[dict[str, Any]]:
    """Returns every chunk for one contract version in document order."""
    container = get_chunks_container()

    chunks = list(
        container.query_items(
            query=(
                "SELECT c.id, c.text, c.pageNumber, c.chunkOrder "
                "FROM c WHERE c.type = @type "
                "AND c.versionId = @versionId"
            ),
            parameters=[
                {
                    "name": "@type",
                    "value": DocumentType.CHUNK.value,
                },
                {
                    "name": "@versionId",
                    "value": version_id,
                },
            ],
            partition_key=organization_id,
        )
    )

    chunks.sort(key=lambda chunk: chunk["chunkOrder"])
    return chunks


def search_chunks_across_versions(
    organization_id: str,
    version_ids: list[str],
    query_embedding: list[float],
    top_k: int,
) -> list[dict[str, Any]]:
    """
    The top_k chunks from any of several versions, nearest first.

    Same scoring as the single-version search. The caller passes the versions to
    look in rather than searching the whole organization, so a superseded
    version can never answer for the contract that replaced it.
    """
    if not version_ids:
        return []

    query = (
        f"SELECT TOP {int(top_k)} c.id, c.text, c.pageNumber, c.versionId, "
        "VectorDistance(c.embedding, @embedding) AS score "
        "FROM c WHERE c.type = @type AND ARRAY_CONTAINS(@versionIds, c.versionId) "
        "AND IS_DEFINED(c.embedding) "
        "ORDER BY VectorDistance(c.embedding, @embedding)"
    )
    return list(
        get_chunks_container().query_items(
            query=query,
            parameters=[
                {"name": "@type", "value": DocumentType.CHUNK.value},
                {"name": "@versionIds", "value": version_ids},
                {"name": "@embedding", "value": query_embedding},
            ],
            partition_key=organization_id,
        )
    )


def score_versions_by_vector(
    organization_id: str,
    version_ids: list[str],
    query_embedding: list[float],
    scan: int,
) -> list[dict[str, Any]]:
    """
    Which versions the question lands in, and how closely, without their text.

    Only ids and scores come back, so this can look at far more chunks than a
    search meant to be read: the text is what costs, not the row count.
    """
    if not version_ids:
        return []

    query = (
        f"SELECT TOP {int(scan)} c.versionId, "
        "VectorDistance(c.embedding, @embedding) AS score "
        "FROM c WHERE c.type = @type AND ARRAY_CONTAINS(@versionIds, c.versionId) "
        "AND IS_DEFINED(c.embedding) "
        "ORDER BY VectorDistance(c.embedding, @embedding)"
    )
    return list(
        get_chunks_container().query_items(
            query=query,
            parameters=[
                {"name": "@type", "value": DocumentType.CHUNK.value},
                {"name": "@versionIds", "value": version_ids},
                {"name": "@embedding", "value": query_embedding},
            ],
            partition_key=organization_id,
        )
    )


def hybrid_search_chunks(
    organization_id: str,
    version_id: str,
    query_embedding: list[float],
    query_text: str,
    top_k: int,
) -> list[dict[str, Any]]:
    """
    The top_k chunks of one version, ranked by meaning and wording together.

    RRF fuses the vector ranking with a full-text one, so a passage found by
    either wins a place. That is what catches clause numbers, party names and
    defined terms, which an embedding on its own reads straight past.
    """
    terms = _search_terms(query_text)
    if not terms:
        return search_chunks_by_vector(organization_id, version_id, query_embedding, top_k)

    # FullTextScore only takes literals, so the terms go into the query text
    # rather than a parameter. _search_terms keeps them to letters and digits,
    # which is what makes that safe.
    literals = ", ".join(f"'{term}'" for term in terms)
    query = (
        f"SELECT TOP {int(top_k)} c.id, c.text, c.pageNumber, c.versionId, "
        "VectorDistance(c.embedding, @embedding) AS score "
        "FROM c WHERE c.type = @type AND c.versionId = @versionId "
        "AND IS_DEFINED(c.embedding) "
        "ORDER BY RANK RRF("
        "VectorDistance(c.embedding, @embedding), "
        f"FullTextScore(c.text, {literals}))"
    )
    return list(
        get_chunks_container().query_items(
            query=query,
            parameters=[
                {"name": "@type", "value": DocumentType.CHUNK.value},
                {"name": "@versionId", "value": version_id},
                {"name": "@embedding", "value": query_embedding},
            ],
            partition_key=organization_id,
        )
    )


# words this short carry no signal of their own and only dilute the text ranking
MIN_TERM_LENGTH = 3

# FullTextScore takes no more than five terms, so the question has to be cut
# down to the words most worth matching on
MAX_TERMS = 5

# the words a contract question almost always contains, which single nothing out
STOP_WORDS = frozenset(
    """
    the and are for you your this that these those with what when where which who whom how why
    can could would should does did done has have had was were will shall may might must
    any all its it is be been being from into out about under over than then there their
    they them our ours not but nor per such same other another each both few more most
    only own too very just also very contract contracts agreement agreements document documents
    """.split()
)


def _search_terms(query_text: str) -> list[str]:
    """
    The few words worth matching on: letters and digits only.

    Nothing else survives, so these are safe to write into the query itself,
    which FullTextScore requires. Longer words come first because they are the
    ones that single a passage out -- "indemnification" finds far less than
    "notice" does.
    """
    words = re.findall(r"[a-z0-9]+", query_text.lower())
    kept = dict.fromkeys(
        word
        for word in words
        if len(word) >= MIN_TERM_LENGTH and word not in STOP_WORDS
    )
    return sorted(kept, key=len, reverse=True)[:MAX_TERMS]


def delete_chunks_for_version(organization_id: str, version_id: str) -> int:
    """Removes every chunk of one version. Returns how many were deleted."""
    container = get_chunks_container()
    rows = list(
        container.query_items(
            query="SELECT c.id FROM c WHERE c.type = @type AND c.versionId = @versionId",
            parameters=[
                {"name": "@type", "value": DocumentType.CHUNK.value},
                {"name": "@versionId", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )
    for row in rows:
        container.delete_item(item=row["id"], partition_key=organization_id)
    return len(rows)


def search_chunks_by_vector(
    organization_id: str,
    version_id: str,
    query_embedding: list[float],
    top_k: int,
) -> list[dict[str, Any]]:
    """
    The top_k chunks of one contract version, nearest first, to query_embedding.

    Each row carries a `score` from VectorDistance: with the container's cosine
    distance function this ranges -1 (least similar) to +1 (most similar).
    ORDER BY VectorDistance(...) is a special case in Cosmos DB's query engine —
    it always sorts nearest-first using the vector index, no ASC/DESC needed.
    """
    query = (
        f"SELECT TOP {int(top_k)} c.id, c.text, c.pageNumber, c.versionId, "
        "VectorDistance(c.embedding, @embedding) AS score "
        "FROM c WHERE c.type = @type AND c.versionId = @versionId AND IS_DEFINED(c.embedding) "
        "ORDER BY VectorDistance(c.embedding, @embedding)"
    )
    return list(
        get_chunks_container().query_items(
            query=query,
            parameters=[
                {"name": "@type", "value": DocumentType.CHUNK.value},
                {"name": "@versionId", "value": version_id},
                {"name": "@embedding", "value": query_embedding},
            ],
            partition_key=organization_id,
        )
    )


def delete_documents_for_versions(
    organization_id: str,
    version_ids: list[str],
) -> int:
    """Delete all chunk-container documents belonging to the given versions."""

    if not version_ids:
        return 0

    container = get_chunks_container()

    rows = list(
        container.query_items(
            query=(
                "SELECT c.id FROM c "
                "WHERE ARRAY_CONTAINS(@versionIds, c.versionId) "
                "AND c.type IN ("
                "@chunkType, @pageType, @clauseType, "
                "@missingClauseType, @missingClauseDecisionType, "
                "@summaryType, @summaryEditType"
                ")"
            ),
            parameters=[
                {"name": "@versionIds", "value": version_ids},
                {"name": "@chunkType", "value": DocumentType.CHUNK.value},
                {"name": "@pageType", "value": DocumentType.PAGE.value},
                {"name": "@clauseType", "value": DocumentType.CLAUSE.value},
                {
                    "name": "@missingClauseType",
                    "value": DocumentType.MISSING_CLAUSE_FINDING.value,
                },
                {
                    "name": "@missingClauseDecisionType",
                    "value": DocumentType.MISSING_CLAUSE_DECISION.value,
                },
                {"name": "@summaryType", "value": DocumentType.SUMMARY.value},
                {
                    "name": "@summaryEditType",
                    "value": DocumentType.SUMMARY_FIELD_EDIT.value,
                },
            ],
            partition_key=organization_id,
        )
    )

    deleted = 0

    for row in rows:
        try:
            container.delete_item(
                item=row["id"],
                partition_key=organization_id,
            )
            deleted += 1
        except exceptions.CosmosResourceNotFoundError:
            # Already deleted by a previous/partial attempt.
            continue

    return deleted
