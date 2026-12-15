from functools import lru_cache

import urllib3
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.database import DatabaseProxy

from app.core.config import settings
from app.documents.shapes import (
    CHUNKS_CONTAINER,
    CONTRACTS_CONTAINER,
    EMBEDDING_DIM,
    PARTITION_KEY_PATH,
)

# the emulator serves a self-signed certificate, so verification is off locally
_VERIFY_TLS = settings.ENV != "development"
if not _VERIFY_TLS:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_VECTOR_EMBEDDINGS = {
    "vectorEmbeddings": [
        {
            "path": "/embedding",
            "dataType": "float32",
            "distanceFunction": "cosine",
            "dimensions": EMBEDDING_DIM,
        }
    ]
}

_CHUNK_INDEXING = {
    "indexingMode": "consistent",
    "automatic": True,
    "includedPaths": [{"path": "/*"}],
    # the raw vector is searched, not range-indexed
    "excludedPaths": [{"path": '/"_etag"/?'}, {"path": "/embedding/*"}],
    "vectorIndexes": [{"path": "/embedding", "type": "quantizedFlat"}],
    # without this a full-text search reads every chunk instead of an index
    "fullTextIndexes": [{"path": "/text"}],
}

# A question is searched by wording as well as by meaning, because an embedding
# is poor at exact terms -- clause numbers, party names, defined terms.
_FULL_TEXT = {
    "defaultLanguage": "en-US",
    "fullTextPaths": [{"path": "/text", "language": "en-US"}],
}


@lru_cache
def get_client() -> CosmosClient:
    """The Cosmos client. Built on first use so importing the app needs no database."""
    if settings.COSMOS_CONNECTION_STRING:
        return CosmosClient.from_connection_string(
            settings.COSMOS_CONNECTION_STRING,
            connection_verify=_VERIFY_TLS,
        )
    return CosmosClient(
        settings.COSMOS_ENDPOINT,
        credential=settings.COSMOS_KEY,
        connection_verify=_VERIFY_TLS,
    )


def get_database() -> DatabaseProxy:
    return get_client().get_database_client(settings.COSMOS_DATABASE)


def get_contracts_container():
    return get_database().get_container_client(CONTRACTS_CONTAINER)


def get_chunks_container():
    return get_database().get_container_client(CHUNKS_CONTAINER)


def create_database_and_containers() -> None:
    """Make the database and both containers if they are not there yet."""
    database = get_client().create_database_if_not_exists(settings.COSMOS_DATABASE)
    database.create_container_if_not_exists(
        id=CONTRACTS_CONTAINER,
        partition_key=PartitionKey(path=PARTITION_KEY_PATH),
    )
    chunks = database.create_container_if_not_exists(
        id=CHUNKS_CONTAINER,
        partition_key=PartitionKey(path=PARTITION_KEY_PATH),
        vector_embedding_policy=_VECTOR_EMBEDDINGS,
        indexing_policy=_CHUNK_INDEXING,
        full_text_policy=_FULL_TEXT,
    )
    _ensure_full_text_index(database, chunks)


def _ensure_full_text_index(database, chunks) -> None:
    """Adds the full-text index to a container made before hybrid search existed."""
    properties = chunks.read()
    if properties.get("fullTextPolicy"):
        return

    indexing = dict(properties["indexingPolicy"])
    indexing["fullTextIndexes"] = _CHUNK_INDEXING["fullTextIndexes"]
    database.replace_container(
        container=chunks,
        partition_key=properties["partitionKey"],
        indexing_policy=indexing,
        vector_embedding_policy=properties.get("vectorEmbeddingPolicy"),
        full_text_policy=_FULL_TEXT,
    )
