from pathlib import Path

from snaptext.core.history import HistoryStore


def test_history_add_search_limit_and_delete(tmp_path: Path):
    store = HistoryStore(tmp_path / "history.db", limit=3)
    id1 = store.add(text="Tiếng Việt một", engine="ppocr_vi", mode="text", confidence=0.95, elapsed_ms=120)
    store.add(text="English two", engine="winrt", mode="text", confidence=0.90, elapsed_ms=40)
    store.add(text="Tiếng Việt ba", engine="vietocr", mode="text", confidence=0.92, elapsed_ms=250)
    store.add(text="Fourth entry", engine="ppocr_vi", mode="text", confidence=0.97, elapsed_ms=110)

    recent = store.recent(10)
    assert len(recent) == 3
    assert recent[0].text == "Fourth entry"
    assert all(item.id != id1 for item in recent)

    found = store.search("Tiếng Việt")
    assert len(found) == 1
    assert found[0].text == "Tiếng Việt ba"

    store.delete(found[0].id)
    assert store.search("Tiếng Việt") == []
