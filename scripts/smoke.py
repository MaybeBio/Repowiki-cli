#!/usr/bin/env python3
"""Canary smoke test for every repowiki-cli backend.

Runs the DeepWiki reverse engines (fast / deep / codemap), the DeepWiki MCP
backend, and zread ask against a pinned repository, asserting each still
returns a well-formed answer. Exits non-zero if any backend fails or changes
shape — the signal to re-check the upstream interfaces.

Usage:
    python scripts/smoke.py [--repo owner/repo] [--question "..."] \
        [--skip fast|deep|codemap|mcp|zread]... [--quick]

``--quick`` skips the slow engines (deep, codemap) for frequent runs. Wire the
script to cron / systemd / CI (e.g. hourly) so upstream interface drift is
caught as a loud failure instead of a silent break in your workflows.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from repowiki.services.deepwiki.client import DeepWikiClient
from repowiki.services.deepwiki.devin import DevinClient
from repowiki.services.zread.client import ZreadClient, load_token

DEFAULT_REPO = "facebook/react"
DEFAULT_QUESTION = "What is the main entry point of this repository?"


async def _fast(repo: str, question: str) -> str:
    a = await DevinClient().ask([repo], question, mode="fast", timeout=120)
    assert a.body.strip(), "empty answer"
    assert a.references, "no references"
    return f"{len(a.body)} chars, {len(a.references)} refs"


async def _deep(repo: str, question: str) -> str:
    a = await DevinClient().ask([repo], question, mode="deep", timeout=300)
    assert a.body.strip(), "empty answer"
    assert a.references, "no references"
    tools = ", ".join(t.tool_name for t in a.tool_calls) or "none"
    return f"{len(a.body)} chars, {len(a.references)} refs, tools=[{tools}]"


async def _codemap(repo: str, question: str) -> str:
    a = await DevinClient().ask([repo], question, mode="codemap", timeout=300)
    data = json.loads(a.body)
    assert isinstance(data.get("traces"), list) and data["traces"], "no traces"
    return f"{len(data['traces'])} traces"


async def _mcp(repo: str, question: str) -> str:
    a = await DeepWikiClient().ask_question(repo, question)
    assert a.body.strip(), "empty answer"
    return f"{len(a.body)} chars"


async def _zread(repo: str, question: str) -> str | None:
    token = load_token()
    if not token:
        return None  # skip: no token configured
    text = await ZreadClient(token=token).ask(repo, question)
    assert text.strip(), "empty answer"
    return f"{len(text)} chars"


CHECKS = {
    "fast": _fast,
    "deep": _deep,
    "codemap": _codemap,
    "mcp": _mcp,
    "zread": _zread,
}
SLOW = {"deep", "codemap"}


async def _run(name: str, fn, repo: str, question: str) -> tuple[str, str, str]:
    try:
        detail = await fn(repo, question)
        if detail is None:
            return name, "SKIP", "no token (ZREAD_TOKEN or ~/.zread_token)"
        return name, "PASS", detail
    except Exception as exc:  # noqa: BLE001 — a canary reports, never crashes
        return name, "FAIL", str(exc)


async def _main(repo: str, question: str, skip: set[str]) -> int:
    names = [n for n in CHECKS if n not in skip]
    results = await asyncio.gather(*(_run(n, CHECKS[n], repo, question) for n in names))
    failed = False
    for name, status, detail in results:
        print(f"{status:4}  {name:8}  {detail}")
        if status == "FAIL":
            failed = True
    return 1 if failed else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--question", default=DEFAULT_QUESTION)
    ap.add_argument("--skip", action="append", default=[], choices=sorted(CHECKS))
    ap.add_argument(
        "--quick", action="store_true", help="skip the slow engines (deep, codemap)"
    )
    args = ap.parse_args()
    skip = set(args.skip) | (SLOW if args.quick else set())
    sys.exit(asyncio.run(_main(args.repo, args.question, skip)))


if __name__ == "__main__":
    main()
