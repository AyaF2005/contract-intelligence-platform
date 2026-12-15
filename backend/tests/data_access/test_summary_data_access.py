from unittest.mock import MagicMock

from app.data_access import summary as summary_data_access
from app.documents.enums import SummaryFieldKey
from app.documents.shapes import utc_now

ORG = "00000000-0000-0000-0000-000000000001"
CONTRACT_ID = "11111111-1111-1111-1111-111111111111"
VERSION_ID = "22222222-2222-2222-2222-222222222222"


def test_record_field_edit_upserts_a_new_row_each_call(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(summary_data_access, "get_chunks_container", lambda: container)

    now = utc_now()
    summary_data_access.record_field_edit(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "Old", "New", "user-1", now
    )
    summary_data_access.record_field_edit(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.PARTIES, "New", "Newer", "user-1", now
    )

    assert container.upsert_item.call_count == 2
    first_id = container.upsert_item.call_args_list[0][0][0]["id"]
    second_id = container.upsert_item.call_args_list[1][0][0]["id"]
    assert first_id != second_id  # every edit gets its own row, none overwrite


def test_record_field_edit_stores_before_and_after(monkeypatch):
    container = MagicMock()
    monkeypatch.setattr(summary_data_access, "get_chunks_container", lambda: container)

    now = utc_now()
    summary_data_access.record_field_edit(
        ORG, CONTRACT_ID, VERSION_ID, SummaryFieldKey.GOVERNING_LAW, "Delaware", "Texas", "user-1", now
    )

    saved = container.upsert_item.call_args[0][0]
    assert saved["previousValue"] == "Delaware"
    assert saved["newValue"] == "Texas"
    assert saved["editedBy"] == "user-1"
    assert saved["fieldKey"] == "governing_law"


def test_get_field_edit_history_returns_only_that_field_oldest_first(monkeypatch):
    container = MagicMock()
    container.query_items.return_value = [
        {"editedAt": "2024-01-03T00:00:00+00:00", "fieldKey": "parties"},
        {"editedAt": "2024-01-01T00:00:00+00:00", "fieldKey": "parties"},
        {"editedAt": "2024-01-02T00:00:00+00:00", "fieldKey": "parties"},
    ]
    monkeypatch.setattr(summary_data_access, "get_chunks_container", lambda: container)

    history = summary_data_access.get_field_edit_history(ORG, VERSION_ID, SummaryFieldKey.PARTIES)

    assert [row["editedAt"] for row in history] == [
        "2024-01-01T00:00:00+00:00",
        "2024-01-02T00:00:00+00:00",
        "2024-01-03T00:00:00+00:00",
    ]


def test_get_field_edit_history_returns_empty_list_for_a_field_never_edited(monkeypatch):
    container = MagicMock()
    container.query_items.return_value = []
    monkeypatch.setattr(summary_data_access, "get_chunks_container", lambda: container)

    history = summary_data_access.get_field_edit_history(ORG, VERSION_ID, SummaryFieldKey.PARTIES)

    assert history == []
