"""Local storage: one SQLite file with full-text search over every imported message, plus a plain profile.md."""
from __future__ import annotations

import functools
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .parsers import Conversation


def _locked(fn):
    """MCP servers call tools from worker threads: share one connection, one call at a time."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return wrapper

PROFILE_TEMPLATE = """# About me

This file is what your AI apps read first. Edit it freely: it is plain Markdown.
memorypass adds lines under "Remembered" when an AI calls the `remember` tool.

## Who I am
-

## What I'm working on
-

## How I like answers
-

## Remembered
"""


def home() -> Path:
    return Path(os.environ.get("MEMORYPASS_HOME") or Path.home() / ".memorypass")


class Store:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or home())
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "memory.db"
        self.profile_path = self.root / "profile.md"
        self._lock = threading.RLock()
        self.con = sqlite3.connect(self.db_path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL, title TEXT,
                created TEXT, n_messages INTEGER, UNIQUE(source, source_id));
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                seq INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, at TEXT);
            CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
                text, content='messages', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
                INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text); END;
            CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
                INSERT INTO messages_fts(messages_fts, rowid, text) VALUES ('delete', old.id, old.text); END;
        """)
        if not self.profile_path.exists():
            self.profile_path.write_text(PROFILE_TEMPLATE, encoding="utf-8")

    # ----------------------------------------------------------------------------------------------- import
    @_locked
    def add(self, conversations: list[Conversation]) -> tuple[int, int]:
        """Insert conversations; re-importing the same export replaces them instead of duplicating.
        Returns (conversations, messages) stored."""
        n_conv = n_msg = 0
        with self.con:
            for conv in conversations:
                old = self.con.execute("SELECT id FROM conversations WHERE source=? AND source_id=?",
                                       (conv.source, conv.source_id)).fetchone()
                summary = (conv.title, conv.created, len(conv.messages))
                if old:
                    cid = old["id"]
                    self.con.execute(
                        "UPDATE conversations SET title=?, created=?, n_messages=? WHERE id=?", (*summary, cid))
                    self.con.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
                else:
                    cur = self.con.execute(
                        "INSERT INTO conversations (source, source_id, title, created, n_messages) VALUES (?,?,?,?,?)",
                        (conv.source, conv.source_id, *summary))
                    cid = cur.lastrowid
                self.con.executemany(
                    "INSERT INTO messages (conversation_id, seq, role, text, at) VALUES (?,?,?,?,?)",
                    [(cid, i, m.role, m.text, m.at) for i, m in enumerate(conv.messages)])
                n_conv += 1
                n_msg += len(conv.messages)
        return n_conv, n_msg

    # ----------------------------------------------------------------------------------------------- read
    @staticmethod
    def _fts_query(query: str) -> str:
        words = re.findall(r"\w+", query, flags=re.UNICODE)
        return " OR ".join(f'"{w}"' for w in words[:12])

    @_locked
    def search(self, query: str, limit: int = 8, role: str = "") -> list[dict]:
        q = self._fts_query(query)
        if not q:
            return []
        sql = """SELECT m.id, m.role, m.at, c.id AS conversation_id, c.title, c.source,
                        snippet(messages_fts, 0, '[', ']', ' ... ', 24) AS snippet
                 FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid
                 JOIN conversations c ON c.id = m.conversation_id
                 WHERE messages_fts MATCH ?""" + (" AND m.role = ?" if role else "") + " ORDER BY rank LIMIT ?"
        args = [q] + ([role] if role else []) + [max(1, min(int(limit), 50))]
        return [dict(r) for r in self.con.execute(sql, args)]

    @_locked
    def conversation(self, conversation_id: int, max_chars: int = 20000) -> dict | None:
        conv = self.con.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        if not conv:
            return None
        out, used = [], 0
        for m in self.con.execute("SELECT role, text, at FROM messages WHERE conversation_id=? ORDER BY seq",
                                  (conversation_id,)):
            text = m["text"]
            if used + len(text) > max_chars:
                out.append({"role": m["role"], "text": text[: max(0, max_chars - used)] + " [truncated]", "at": m["at"]})
                break
            out.append(dict(m))
            used += len(text)
        return {**dict(conv), "messages": out}

    @_locked
    def recent(self, limit: int = 10) -> list[dict]:
        return [dict(r) for r in self.con.execute(
            "SELECT id, source, title, created, n_messages FROM conversations ORDER BY created DESC LIMIT ?",
            (max(1, min(int(limit), 100)),))]

    @_locked
    def stats(self) -> dict:
        rows = self.con.execute("SELECT source, COUNT(*) n, SUM(n_messages) m FROM conversations GROUP BY source")
        return {r["source"]: {"conversations": r["n"], "messages": r["m"] or 0} for r in rows}

    # ----------------------------------------------------------------------------------------------- profile
    @_locked
    def profile(self) -> str:
        return self.profile_path.read_text(encoding="utf-8")

    @_locked
    def remember(self, fact: str) -> str:
        fact = " ".join(fact.split())
        if not fact:
            raise ValueError("Nothing to remember.")
        if len(fact) > 500:
            raise ValueError("Keep each fact under 500 characters.")
        text = self.profile()
        if fact.lower() in text.lower():
            return "Already in the profile."
        day = datetime.now(timezone.utc).date().isoformat()
        if "## Remembered" not in text:
            text = text.rstrip() + "\n\n## Remembered\n"
        text = text.rstrip() + f"\n- {fact} ({day})\n"
        self.profile_path.write_text(text, encoding="utf-8")
        return "Saved to profile.md."

    @_locked
    def close(self):
        self.con.close()
