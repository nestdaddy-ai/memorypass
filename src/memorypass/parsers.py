"""Readers for the data exports of ChatGPT, Claude and Gemini.

Each reader yields Conversation objects. They accept a .zip export, the unzipped folder, or the JSON file itself,
and never touch the network.
"""
from __future__ import annotations

import html
import io
import json
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class Message:
    role: str            # "user" or "assistant"
    text: str
    at: str = ""          # ISO 8601, UTC, when known


@dataclass
class Conversation:
    source: str          # "chatgpt" | "claude" | "gemini"
    source_id: str
    title: str
    created: str = ""
    messages: list[Message] = field(default_factory=list)


def _iso(value) -> str:
    """Seconds since epoch or an ISO string -> ISO 8601 UTC ('' when unknown)."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat(timespec="seconds")
    text = str(value).strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except ValueError:
        return ""


class ExportFiles:
    """Read named files from a .zip, a folder, or a single file, without extracting anything to disk."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._zip = zipfile.ZipFile(self.path) if self.path.is_file() and zipfile.is_zipfile(self.path) else None

    def names(self) -> list[str]:
        if self._zip:
            return [n for n in self._zip.namelist() if not n.endswith("/")]
        if self.path.is_dir():
            return [p.relative_to(self.path).as_posix() for p in self.path.rglob("*") if p.is_file()]
        return [self.path.name]

    def read(self, name: str) -> bytes:
        if self._zip:
            return self._zip.read(name)
        if self.path.is_dir():
            return (self.path / name).read_bytes()
        return self.path.read_bytes()

    def find(self, pattern: str) -> list[str]:
        rx = re.compile(pattern, re.IGNORECASE)
        return [n for n in self.names() if rx.search(n)]


# --------------------------------------------------------------------------------------------------- ChatGPT
def _chatgpt_text(content: dict) -> str:
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    if isinstance(parts, list):
        out = [p if isinstance(p, str) else (p.get("text") or "") for p in parts if isinstance(p, (str, dict))]
        return "\n".join(t for t in out if t).strip()
    return (content.get("text") or "").strip()


def parse_chatgpt(data: list) -> Iterator[Conversation]:
    """ChatGPT conversations.json: a list of conversations, each a tree of nodes in `mapping`.
    We follow the branch that ends at `current_node` (what the user last saw)."""
    for conv in data or []:
        if not isinstance(conv, dict):
            continue
        mapping = conv.get("mapping") or {}
        node_id = conv.get("current_node")
        chain = []
        seen = set()
        while node_id and node_id in mapping and node_id not in seen:
            seen.add(node_id)
            chain.append(mapping[node_id])
            node_id = mapping[node_id].get("parent")
        messages = []
        for node in reversed(chain):
            msg = node.get("message") or {}
            role = ((msg.get("author") or {}).get("role")) or ""
            if role not in ("user", "assistant"):
                continue
            if (msg.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
                continue
            text = _chatgpt_text(msg.get("content") or {})
            if text:
                messages.append(Message(role, text, _iso(msg.get("create_time"))))
        if messages:
            yield Conversation("chatgpt", str(conv.get("id") or conv.get("conversation_id") or ""),
                               (conv.get("title") or "Untitled").strip(), _iso(conv.get("create_time")), messages)


# --------------------------------------------------------------------------------------------------- Claude
def _claude_text(msg: dict) -> str:
    content = msg.get("content")
    if isinstance(content, list):
        parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
        text = "\n".join(p for p in parts if p).strip()
        if text:
            return text
    return (msg.get("text") or "").strip()


def parse_claude(data: list) -> Iterator[Conversation]:
    """Claude conversations.json: a list of conversations with a flat `chat_messages` list."""
    for conv in data or []:
        if not isinstance(conv, dict):
            continue
        messages = []
        for msg in conv.get("chat_messages") or []:
            sender = msg.get("sender")
            role = "user" if sender == "human" else "assistant" if sender == "assistant" else ""
            text = _claude_text(msg)
            if role and text:
                messages.append(Message(role, text, _iso(msg.get("created_at"))))
        if messages:
            yield Conversation("claude", str(conv.get("uuid") or ""), (conv.get("name") or "Untitled").strip(),
                               _iso(conv.get("created_at")), messages)


# --------------------------------------------------------------------------------------------------- Gemini
_TAG = re.compile(r"<[^>]+>")


def _strip_html(value: str) -> str:
    return html.unescape(_TAG.sub(" ", value or "")).replace("\xa0", " ").strip()


def parse_gemini(data: list) -> Iterator[Conversation]:
    """Google Takeout 'My Activity/Gemini Apps/MyActivity.json': one record per prompt.
    Each record becomes a one-turn conversation (Takeout does not group turns into chats)."""
    for i, rec in enumerate(data or []):
        if not isinstance(rec, dict) or "gemini" not in (rec.get("header") or "").lower():
            continue
        title = (rec.get("title") or "").strip()
        prompt = re.sub(r"^(Prompted|Asked)\s+", "", title).strip()
        answer = " ".join(_strip_html(x.get("html", "")) for x in rec.get("safeHtmlItem") or [] if isinstance(x, dict))
        at = _iso(rec.get("time"))
        messages = [Message("user", prompt, at)] if prompt else []
        if answer:
            messages.append(Message("assistant", re.sub(r"\s+", " ", answer).strip(), at))
        if messages:
            yield Conversation("gemini", f"gemini-{rec.get('time') or i}", prompt[:80] or "Gemini prompt", at, messages)


# --------------------------------------------------------------------------------------------------- detection
def detect_and_parse(path: str | Path) -> tuple[str, list[Conversation]]:
    """Work out which product an export came from and parse it. Raises ValueError if it is not recognised."""
    files = ExportFiles(path)
    gem = files.find(r"(^|/)(My Activity|Meine Aktivit)[^/]*/Gemini[^/]*/MyActivity\.json$") or files.find(r"Gemini.*MyActivity\.json$")
    if gem:
        return "gemini", list(parse_gemini(json.loads(files.read(gem[0]))))
    convs = files.find(r"(^|/)conversations\.json$")
    if not convs:
        raise ValueError("No conversations.json or Gemini MyActivity.json found. Point memorypass at the export .zip "
                         "or the unzipped folder.")
    data = json.load(io.BytesIO(files.read(convs[0])))
    sample = next((c for c in data if isinstance(c, dict)), {}) if isinstance(data, list) else {}
    if "mapping" in sample:
        return "chatgpt", list(parse_chatgpt(data))
    if "chat_messages" in sample:
        return "claude", list(parse_claude(data))
    raise ValueError("conversations.json found, but it does not look like a ChatGPT or Claude export.")
