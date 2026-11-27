"""memorypass command line."""
from __future__ import annotations

import argparse
import sys

from . import __version__


def _n(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def _cmd_import(args) -> int:
    from .parsers import detect_and_parse
    from .store import Store
    st = Store()
    total_c = total_m = 0
    for path in args.exports:
        try:
            source, convs = detect_and_parse(path)
        except (ValueError, OSError) as exc:
            print(f"[SKIP] {path}: {exc}", file=sys.stderr)
            continue
        c, m = st.add(convs)
        total_c += c
        total_m += m
        print(f"[OK] {path}: {source}, {_n(c, 'conversation')}, {_n(m, 'message')}")
    print(f"Stored in {st.root}. Profile: {st.profile_path}")
    if total_c:
        print("Next: open profile.md and fill in a few lines about yourself, then run `memorypass install <app>`.")
    return 0 if total_c else 1


def _cmd_search(args) -> int:
    from .store import Store
    hits = Store().search(" ".join(args.query), args.limit)
    if not hits:
        print("No matches.")
        return 1
    for h in hits:
        print(f"#{h['conversation_id']} [{h['source']}] {h['title']} ({(h['at'] or '')[:10]}): {h['snippet']}")
    return 0


def _cmd_stats(args) -> int:
    from .store import Store
    st = Store()
    s = st.stats()
    if not s:
        print("Nothing imported yet. Run: memorypass import <your-export.zip>")
    for source, v in s.items():
        print(f"{source}: {_n(v['conversations'], 'conversation')}, {_n(v['messages'], 'message')}")
    print(f"Data folder: {st.root}")
    return 0


def _cmd_install(args) -> int:
    from .install import install
    path = install(args.app)
    print(f"[OK] Added memorypass to {path}. Restart {args.app} to load it.")
    return 0


def _cmd_remember(args) -> int:
    from .store import Store
    print(Store().remember(" ".join(args.fact)))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="memorypass", description="Take your AI memory with you.")
    p.add_argument("--version", action="version", version=f"memorypass {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("import", help="import ChatGPT, Claude or Gemini exports (.zip or folder)")
    s.add_argument("exports", nargs="+")
    s.set_defaults(fn=_cmd_import)

    s = sub.add_parser("search", help="search your imported history")
    s.add_argument("query", nargs="+")
    s.add_argument("--limit", type=int, default=8)
    s.set_defaults(fn=_cmd_search)

    s = sub.add_parser("stats", help="what has been imported")
    s.set_defaults(fn=_cmd_stats)

    s = sub.add_parser("remember", help="add a fact to your profile")
    s.add_argument("fact", nargs="+")
    s.set_defaults(fn=_cmd_remember)

    s = sub.add_parser("install", help="add memorypass to an AI app's MCP config")
    s.add_argument("app", choices=["claude-desktop", "cursor", "claude-code"])
    s.set_defaults(fn=_cmd_install)

    s = sub.add_parser("serve", help="run the MCP server (your AI app starts this for you)")
    s.set_defaults(fn=lambda a: (__import__("memorypass.server", fromlist=["run"]).run(), 0)[1])

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
