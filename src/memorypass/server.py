"""The local MCP server: lets Claude, Cursor, Claude Code or any MCP app read your profile and search your history."""
from __future__ import annotations

import json

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP

from .store import Store

INSTRUCTIONS = (
    "memorypass holds the user's own profile and their imported ChatGPT, Claude and Gemini chat history, "
    "stored on their machine. Call get_profile at the start of a conversation to know who you are talking to. "
    "Use search_history when the user refers to something they discussed before, and read_conversation for detail. "
    "Call remember when the user shares a lasting fact or preference they would want every AI to know."
)


def build(store: Store | None = None) -> FastMCP:
    st = store or Store()
    mcp = FastMCP("memorypass", instructions=INSTRUCTIONS)

    @mcp.tool()
    def get_profile() -> str:
        """The user's profile (profile.md): who they are, what they work on, how they like answers."""
        return st.profile()

    @mcp.tool()
    def search_history(query: str, limit: int = 8, only_user_messages: bool = False) -> str:
        """Full-text search over every imported conversation. Returns matching snippets with conversation ids."""
        hits = st.search(query, limit, "user" if only_user_messages else "")
        if not hits:
            return "No matches."
        return json.dumps(hits, ensure_ascii=False, indent=1)

    @mcp.tool()
    def read_conversation(conversation_id: int) -> str:
        """Read one imported conversation (long ones are truncated)."""
        conv = st.conversation(int(conversation_id))
        return json.dumps(conv, ensure_ascii=False, indent=1) if conv else "No such conversation."

    @mcp.tool()
    def recent_conversations(limit: int = 10) -> str:
        """The most recent imported conversations: id, source, title, date."""
        return json.dumps(st.recent(limit), ensure_ascii=False, indent=1)

    @mcp.tool()
    def remember(fact: str) -> str:
        """Add a lasting fact or preference to the user's profile so every AI app knows it next time."""
        try:
            return st.remember(fact)
        except ValueError as exc:
            return str(exc)

    return mcp


def run() -> None:
    build().run()
