import json
import zipfile

import pytest

from memorypass.install import install
from memorypass.parsers import Conversation, Message, detect_and_parse
from memorypass.store import Store

CHATGPT = [{
    "id": "c1", "title": "Trip to Kyoto", "create_time": 1732000000.0, "current_node": "n3",
    "mapping": {
        "n0": {"id": "n0", "message": None, "parent": None, "children": ["n1"]},
        "n1": {"id": "n1", "parent": "n0", "children": ["n2", "x"], "message": {
            "author": {"role": "user"}, "create_time": 1732000001.0,
            "content": {"content_type": "text", "parts": ["I am vegetarian, plan a Kyoto food day"]}}},
        "x": {"id": "x", "parent": "n1", "children": [], "message": {
            "author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["abandoned branch"]}}},
        "n2": {"id": "n2", "parent": "n1", "children": ["n3"], "message": {
            "author": {"role": "assistant"}, "create_time": 1732000002.0,
            "content": {"content_type": "text", "parts": ["Start at Nishiki Market tofu stalls."]}}},
        "n3": {"id": "n3", "parent": "n2", "children": [], "message": {
            "author": {"role": "user"}, "create_time": 1732000003.0,
            "content": {"content_type": "text", "parts": ["perfect, thanks"]}}},
    },
}]

CLAUDE = [{
    "uuid": "u1", "name": "Rust borrow checker", "created_at": "2026-11-01T10:00:00Z",
    "chat_messages": [
        {"sender": "human", "text": "", "created_at": "2026-11-01T10:00:01Z",
         "content": [{"type": "text", "text": "Why does my Rust code fail to borrow twice?"}]},
        {"sender": "assistant", "text": "You hold a mutable reference while borrowing again.",
         "created_at": "2026-11-01T10:00:02Z"},
    ],
}]

GEMINI = [
    {"header": "Gemini Apps", "title": "Prompted best espresso grind size", "time": "2026-11-02T08:00:00.000Z",
     "safeHtmlItem": [{"html": "<p>Use a <b>fine</b> grind, like table salt.</p>"}]},
    {"header": "Search", "title": "Searched for something else", "time": "2026-11-02T09:00:00.000Z"},
]


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORYPASS_HOME", str(tmp_path / "mp"))
    st = Store()
    yield st
    st.close()


def _zip(tmp_path, name, files):
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as z:
        for n, data in files.items():
            z.writestr(n, json.dumps(data))
    return path


def test_chatgpt_follows_current_branch(tmp_path):
    source, convs = detect_and_parse(_zip(tmp_path, "gpt.zip", {"conversations.json": CHATGPT}))
    assert source == "chatgpt"
    texts = [m.text for m in convs[0].messages]
    assert texts == ["I am vegetarian, plan a Kyoto food day", "Start at Nishiki Market tofu stalls.", "perfect, thanks"]
    assert "abandoned branch" not in texts
    assert convs[0].created.startswith("2024-11-19")


def test_claude_reads_content_blocks(tmp_path):
    folder = tmp_path / "claude"
    folder.mkdir()
    (folder / "conversations.json").write_text(json.dumps(CLAUDE))
    source, convs = detect_and_parse(folder)
    assert source == "claude"
    assert convs[0].messages[0].role == "user"
    assert "borrow twice" in convs[0].messages[0].text


def test_gemini_takeout_keeps_only_gemini_records(tmp_path):
    path = _zip(tmp_path, "takeout.zip", {"Takeout/My Activity/Gemini Apps/MyActivity.json": GEMINI})
    source, convs = detect_and_parse(path)
    assert source == "gemini" and len(convs) == 1
    assert convs[0].messages[0].text == "best espresso grind size"
    assert convs[0].messages[1].text == "Use a fine grind, like table salt."


def test_unknown_export_is_refused(tmp_path):
    with pytest.raises(ValueError):
        detect_and_parse(_zip(tmp_path, "other.zip", {"notes.json": {"a": 1}}))


def test_store_search_and_reimport_does_not_duplicate(tmp_path, store):
    _, convs = detect_and_parse(_zip(tmp_path, "gpt.zip", {"conversations.json": CHATGPT}))
    assert store.add(convs) == (1, 3)
    assert store.add(convs) == (1, 3)
    assert store.stats() == {"chatgpt": {"conversations": 1, "messages": 3}}
    hits = store.search("vegetarian kyoto")
    assert hits and hits[0]["title"] == "Trip to Kyoto"
    conv = store.conversation(hits[0]["conversation_id"])
    assert len(conv["messages"]) == 3
    assert store.search("") == []


def test_reimport_preserves_conversation_id_and_refreshes_search(store):
    first = Conversation("chatgpt", "first", "Old title", messages=[Message("user", "papaya")])
    other = Conversation("chatgpt", "other", "Another chat", messages=[Message("user", "pear")])
    store.add([first, other])
    first_id = store.search("papaya")[0]["conversation_id"]

    updated = Conversation("chatgpt", "first", "New title", messages=[Message("user", "mango")])
    assert store.add([updated]) == (1, 1)

    hit = store.search("mango")[0]
    assert hit["conversation_id"] == first_id
    assert store.conversation(first_id)["title"] == "New title"
    assert store.conversation(first_id)["messages"][0]["text"] == "mango"
    assert not store.search("papaya")
    assert store.search("pear")[0]["title"] == "Another chat"


def test_remember_appends_once(store):
    assert store.remember("Prefers answers in British English") == "Saved to profile.md."
    assert store.remember("prefers answers in british english") == "Already in the profile."
    assert "Prefers answers in British English" in store.profile()
    with pytest.raises(ValueError):
        store.remember("   ")


def test_install_keeps_existing_servers(tmp_path):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}))
    install("cursor", cfg)
    data = json.loads(cfg.read_text())
    assert set(data["mcpServers"]) == {"other", "memorypass"}
    assert (tmp_path / "mcp.json.memorypass.bak").exists()


def test_mcp_tools_are_registered(store):
    import asyncio

    from memorypass.server import build
    mcp = build(store)
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == {"get_profile", "search_history", "read_conversation", "recent_conversations", "remember"}


def test_store_works_from_worker_threads(tmp_path, store):
    """MCP SDKs run sync tools in worker threads; SQLite must not be thread-bound."""
    import sqlite3
    import threading

    _, convs = detect_and_parse(_zip(tmp_path, "gpt.zip", {"conversations.json": CHATGPT}))
    store.add(convs)
    results, errors = [], []

    def worker():
        try:
            results.append(len(store.search("kyoto")))
        except sqlite3.ProgrammingError as exc:  # pragma: no cover - the failure we guard against
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and results == [1, 1, 1, 1]
