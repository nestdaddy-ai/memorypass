"""Add memorypass to the MCP config of Claude Desktop, Cursor or Claude Code (existing servers are kept)."""
from __future__ import annotations

import json
import os
import platform
import shutil
import sys
from pathlib import Path


def _claude_desktop() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"
    if system == "Windows":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "Claude/claude_desktop_config.json"
    return Path.home() / ".config/Claude/claude_desktop_config.json"


TARGETS = {
    "claude-desktop": _claude_desktop,
    "cursor": lambda: Path.home() / ".cursor/mcp.json",
    "claude-code": lambda: Path.home() / ".claude.json",
}


def server_entry() -> dict:
    exe = shutil.which("memorypass")
    if exe:
        return {"command": exe, "args": ["serve"]}
    return {"command": sys.executable, "args": ["-m", "memorypass", "serve"]}


def install(target: str, config_path: Path | None = None) -> Path:
    if target not in TARGETS:
        raise ValueError(f"Unknown app '{target}'. Choose one of: {', '.join(TARGETS)}")
    path = Path(config_path or TARGETS[target]())
    data = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8").strip()
        if raw:
            data = json.loads(raw)
            backup = path.with_suffix(path.suffix + ".memorypass.bak")
            backup.write_text(raw, encoding="utf-8")
    data.setdefault("mcpServers", {})["memorypass"] = server_entry()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path
