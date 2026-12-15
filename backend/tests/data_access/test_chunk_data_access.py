from typing import Any

import app.data_access.chunks as chunk_data

ORG = "00000000-0000-0000-0000-000000000001"


class FakeContainer:
    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self.calls: list[dict[str, Any]] = []

    def query_items(self, **kwargs):
        self.calls.append(kwargs)
        return list(self.rows)


def test_chunks_are_returned_in_chunk_order(monkeypatch):
    container = FakeContainer(
        [
            {
                "id": "chunk-2",
                "chunkOrder": 2,
                "text": "Second chunk",
            },
            {
                "id": "chunk-1",
                "chunkOrder": 1,
                "text": "First chunk",
            },
        ]
    )

    monkeypatch.setattr(
        chunk_data,
        "get_chunks_container",
        lambda: container,
    )

    chunks = chunk_data.get_chunks_for_version(
        ORG,
        "version-1",
    )

    assert [chunk["id"] for chunk in chunks] == [
        "chunk-1",
        "chunk-2",
    ]
    assert container.calls[0]["partition_key"] == ORG
