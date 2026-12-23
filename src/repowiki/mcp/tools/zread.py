"""Zread tools exposed over MCP."""

from __future__ import annotations

import re

from mcp.server.fastmcp import FastMCP

from repowiki.services.zread.client import (
    ZreadClient,
    ZreadNotFoundError,
    load_token,
)
from repowiki.shared.repo import normalize_repo

from ..common import require_nonempty, require_question, resolve_lang, resolve_model
from ..runtime import runtime


def _format_last_commit(value: object) -> str:
    if not isinstance(value, dict):
        return str(value)
    parts = [f"{k!r}: {v!r}" for k, v in value.items()]
    return "{" + ", ".join(parts) + "}"


async def zread_structure(repo: str, lang: str | None = None) -> str:
    """Return the Zread wiki structure (page outline) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        lang: Optional wiki language (``zh`` or ``en``); defaults to ``ZREAD_LANG``
            or ``"en"``.

    Returns:
        One line per page: ``<order>  <section/group/topic>  (<slug>)``.
        Use the slugs with ``zread_contents(repo, slug=...)``.
    """
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    _, pages = await runtime.cached(
        ("zread", "outline", lang_value, resolved),
        lambda: client.outline(resolved),
    )
    lines = []
    for p in pages:
        title = "/".join(x for x in (p.section, p.group, p.topic) if x) or p.slug
        lines.append(f"{p.order:02d}  {title}  ({p.slug})")
    return "\n".join(lines)


async def zread_contents(
    repo: str,
    slug: str | None = None,
    file: str | None = None,
    start: int | None = None,
    end: int | None = None,
    lang: str | None = None,
) -> str:
    """Return the contents of a Zread wiki page or a repository file.

    Provide either ``slug`` (a page slug from ``zread_structure``) or ``file``
    (a repository file path), never both. When ``slug`` is omitted and no
    ``file`` is given, the default wiki page is returned.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        slug: Optional wiki page slug from ``zread_structure``.
        file: Optional repository file path to read instead of a wiki page.
        start: Optional first line number (1-based) for ``file`` reads.
        end: Optional last line number (inclusive) for ``file`` reads.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        Markdown page contents, or the requested file contents.
    """
    if slug is not None:
        slug = slug.strip() or None
    if slug and file:
        raise ValueError("provide either slug or file, not both")
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    if file:
        info = await runtime.cached(
            ("zread", "info", lang_value, resolved),
            lambda: client.repo_info(resolved),
        )
        repo_id = str(info.get("repo_id") or "")
        if not repo_id:
            raise ZreadNotFoundError(f"no repo_id for {resolved}")
        return await client.read_file(repo_id, file, start, end)
    return await client.page(resolved, slug)


async def zread_ask(
    repo: str,
    question: str,
    model: str | None = None,
    lang: str | None = None,
) -> str:
    """Ask Zread a question about a repository.

    Requires a Zread token (``ZREAD_TOKEN`` or ``~/.zread_token``).

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        question: Non-empty natural-language question about the repository.
        model: Optional model name; defaults to ``ZREAD_MODEL`` or auto-detected.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        The answer text.
    """
    require_question(question)
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(
        lang=lang_value,
        model=resolve_model(model),
        token=load_token(),
        http=runtime.zread_http(lang_value),
    )
    return await client.ask(resolved, question)


def _format_search(results: list) -> str:
    if not results:
        return "No results."
    lines = []
    for r in results:
        title = str(r.get("title") or "").strip()
        slug = str(r.get("slug") or "").strip()
        heading = title or slug
        if title and slug and slug != title:
            heading = f"{title}  ({slug})"
        lines.append(f"## {heading}")
        for m in r.get("matches", []):
            if isinstance(m, dict):
                text = m.get("highlight") or m.get("content") or ""
            else:
                text = m
            text = re.sub(r"<[^>]+>", "", str(text))
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                lines.append(f"- {text}")
        lines.append("")
    return "\n".join(lines).strip()


async def zread_search(repo: str, query: str, lang: str | None = None) -> str:
    """Search a Zread wiki for a query.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        query: Search text.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        Markdown list of matching pages with highlighted snippets, or
        ``"No results."`` when nothing matches.
    """
    require_nonempty(query, "query")
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    results = await client.search_wiki(resolved, query)
    return _format_search(results)


async def zread_stat(repo: str, lang: str | None = None) -> str:
    """Return Zread metadata (repo info) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        Markdown bullet list of metadata fields, or ``"No data."`` when empty.
    """
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    data = await runtime.cached(
        ("zread", "info", lang_value, resolved),
        lambda: client.repo_info(resolved),
    )
    if not data:
        return "No data."
    lines = []
    for k, v in data.items():
        if k == "last_commit":
            lines.append(f"- {k}: {_format_last_commit(v)}")
        else:
            lines.append(f"- {k}: {v}")
    return "\n".join(lines)


def register(mcp: FastMCP) -> None:
    """Attach the Zread tools to a FastMCP server."""
    for fn in (zread_structure, zread_contents, zread_ask, zread_search, zread_stat):
        mcp.tool()(fn)
