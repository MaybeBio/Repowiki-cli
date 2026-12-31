"""Zread tools exposed over MCP."""

from __future__ import annotations

import re

from mcp.server.fastmcp import FastMCP

from repowiki.services.zread.client import (
    ZreadClient,
    ZreadNotFoundError,
    load_token,
)
from repowiki.shared.export import export_pages_named, fetch_pages
from repowiki.shared.github import format_stale
from repowiki.shared.repo import normalize_repo

from ..common import require_nonempty, require_question, resolve_lang, resolve_model
from ..runtime import runtime

_FRONTMATTER_RE = re.compile(r"^\s*---\s*(?:\n.*?\n---\s*|\b.*?---\s*)", re.S)


def _truncate(text: str, max_chars: int | None) -> str:
    if max_chars is None:
        return text
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}\n\n... [truncated: showing {max_chars} of {len(text)} chars]"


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
    max_chars: int | None = None,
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
        max_chars: Optional cap on returned characters; longer output is
            truncated with a note.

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
        text = await client.read_file(repo_id, file, start, end)
    else:
        text = await client.page(resolved, slug)
    return _truncate(text, max_chars)


async def zread_ask(
    repo: str,
    question: str,
    model: str | None = None,
    lang: str | None = None,
    talk_id: str | None = None,
    parent_message_id: str | None = None,
    include_thread: bool = True,
) -> str:
    """Ask Zread a question about a repository, optionally continuing a thread.

    Requires a Zread token (``ZREAD_TOKEN`` or ``~/.zread_token``). When
    ``include_thread`` is true (default), the answer ends with a
    ``talk_id`` / ``parent_message_id`` block; pass both back to ask a
    follow-up in the same conversation. Omitting ``talk_id`` starts a new talk.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        question: Non-empty natural-language question about the repository.
        model: Optional model name; defaults to ``ZREAD_MODEL`` or auto-detected.
        lang: Optional wiki language (``zh`` or ``en``).
        talk_id: Optional talk id from a previous ``zread_ask`` answer.
        parent_message_id: Optional assistant message id from the previous
            answer (required to continue a thread).
        include_thread: Append the thread ids to the answer (default True).

    Returns:
        The answer text, optionally ending with thread ids.
    """
    require_question(question)
    if parent_message_id and not talk_id:
        raise ValueError("parent_message_id requires talk_id")
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(
        lang=lang_value,
        model=resolve_model(model),
        token=load_token(),
        http=runtime.zread_http(lang_value),
    )
    talk = await client.open_talk(
        resolved,
        talk_id=talk_id,
        parent_message_id=parent_message_id or "",
    )
    answer = await talk.ask(question)
    if include_thread:
        ids = []
        if talk.talk_id:
            ids.append(f"talk_id: {talk.talk_id}")
        if talk.parent_message_id:
            ids.append(f"parent_message_id: {talk.parent_message_id}")
        if ids:
            answer = f"{answer}\n\n---\n" + "\n".join(ids)
    return answer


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
            text = _FRONTMATTER_RE.sub("", text)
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


async def zread_stat(
    repo: str, lang: str | None = None, stale: bool = False
) -> str:
    """Return Zread metadata (repo info) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        lang: Optional wiki language (``zh`` or ``en``).
        stale: Compare ``last_commit`` against GitHub HEAD and append a
            staleness verdict.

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
    if data:
        lines = []
        for k, v in data.items():
            if k == "last_commit":
                lines.append(f"- {k}: {_format_last_commit(v)}")
            else:
                lines.append(f"- {k}: {v}")
        text = "\n".join(lines)
    else:
        text = "No data."
    if stale:
        last_commit = data.get("last_commit") if isinstance(data, dict) else None
        zread_sha = (
            last_commit.get("hash") if isinstance(last_commit, dict) else None
        )
        try:
            head = await client.github_head(resolved)
        except Exception as exc:
            text += "\n\n" + f"{format_stale({'wiki_sha': zread_sha or ''})} ({exc})"
        else:
            text += "\n\n" + format_stale(
                {
                    "wiki_sha": zread_sha or "",
                    "github_sha": head.get("sha") or "",
                    "github_when": head.get("when") or "",
                }
            )
    return text


def _repo_name(item: dict) -> str:
    for key in ("name", "repo", "repo_name", "full_name", "slug"):
        if item.get(key):
            return str(item[key])
    owner = item.get("owner")
    if owner:
        name = item.get("name")
        return f"{owner}/{name}" if name else str(owner)
    return str(item.get("id", "?"))


def _format_repos(items: list) -> str:
    if not items:
        return "No results."
    lines = []
    for it in items:
        if not isinstance(it, dict):
            lines.append(f"- {it}")
            continue
        name = _repo_name(it)
        bits = []
        for key in ("language", "lang"):
            if it.get(key):
                bits.append(str(it[key]))
        stars = it.get("stars", it.get("stargazers_count"))
        if stars is not None:
            bits.append(f"{stars} stars")
        suffix = f" ({', '.join(bits)})" if bits else ""
        lines.append(f"- {name}{suffix}")
    return "\n".join(lines)


def _format_trending(groups: list) -> str:
    if not groups:
        return "No results."
    lines = []
    for g in groups:
        if not isinstance(g, dict):
            lines.append(f"- {g}")
            continue
        lines.append(f"## {g.get('title') or g.get('time_span') or ''}")
        for r in g.get("repos", []):
            lines.append(f"- {_repo_name(r)}" if isinstance(r, dict) else f"- {r}")
        lines.append("")
    return "\n".join(lines).strip()


async def zread_find(
    query: str, limit: int | None = None, lang: str | None = None
) -> str:
    """Search Zread for repositories matching a query.

    Args:
        query: Non-empty search query, e.g. a repository name or keyword.
        limit: Optional maximum number of results to return.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        Markdown list of matching repositories, or ``"No results."``.
    """
    require_nonempty(query, "query")
    if limit is not None and limit < 1:
        raise ValueError("limit must be at least 1")
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    items = await client.search_repos(query)
    if limit is not None:
        items = items[:limit]
    return _format_repos(items)


async def zread_top(weeks: int | None = None, lang: str | None = None) -> str:
    """Show Zread's trending repositories.

    Args:
        weeks: Optional maximum number of week-groups to return.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        Markdown list of trending repository groups.
    """
    if weeks is not None and weeks < 1:
        raise ValueError("weeks must be at least 1")
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    groups = await client.trending()
    if weeks is not None:
        groups = groups[:weeks]
    return _format_trending(groups)


async def zread_rand(topic: str | None = None, lang: str | None = None) -> str:
    """Get a random Zread repository recommendation, optionally by topic.

    Args:
        topic: Optional GitHub topic to filter by, e.g. ``"python"``.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        Markdown list of recommended repositories.
    """
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    data = await client.recommend(topic or "")
    repos = data.get("repos", []) if isinstance(data, dict) else []
    return _format_repos(repos)


async def zread_cp(
    repo: str,
    output_dir: str | None = None,
    concurrency: int = 5,
    lang: str | None = None,
) -> str:
    """Export a repository's whole Zread wiki as Markdown files.

    Writes one ``<slug>.md`` per page plus ``llms.txt``, ``README.md``, and
    ``llms-full.txt``. ``output_dir`` may be absolute or relative to the MCP
    server's current working directory; when omitted it defaults to
    ``owner_repo``.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        output_dir: Optional destination directory.
        concurrency: Maximum number of pages to fetch in parallel.
        lang: Optional wiki language (``zh`` or ``en``).

    Returns:
        A confirmation line ``Exported N pages to <dir>``.
    """
    if concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    resolved = normalize_repo(repo)
    lang_value = resolve_lang(lang)
    client = ZreadClient(lang=lang_value, http=runtime.zread_http(lang_value))
    _, pages = await runtime.cached(
        ("zread", "outline", lang_value, resolved),
        lambda: client.outline(resolved),
    )

    async def fetch_page(page):
        markdown = await client.page(resolved, page.slug)
        return f"{page.slug}.md", page.topic, markdown

    entries = await fetch_pages(pages, fetch_page, concurrency)
    full = "\n\n".join(f"# {title}\n\n{md}" for _fname, title, md in entries)
    out = output_dir or resolved.replace("/", "_")
    count = export_pages_named(out, resolved, entries, full)
    return f"Exported {count} pages to {out}"


async def zread_refresh(repo: str) -> str:
    """Request a re-index (refresh) of a repository's wiki on zread.ai.

    This changes upstream state: zread.ai re-indexes the repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        A confirmation line ``Refreshed <repo>.``.
    """
    resolved = normalize_repo(repo)
    token = load_token()
    if not token:
        raise ValueError(
            "ZREAD_TOKEN is not set; set it (or create ~/.zread_token) to "
            "refresh a repository"
        )
    lang_value = resolve_lang(None)
    client = ZreadClient(
        lang=lang_value, token=token, http=runtime.zread_http(lang_value)
    )
    await client.refresh(resolved)
    return f"Refreshed {resolved}."


async def zread_submit(repo: str) -> str:
    """Submit a repository for indexing on zread.ai.

    Requires a Zread token (``ZREAD_TOKEN`` or ``~/.zread_token``). This
    changes upstream state by queuing the repository for indexing.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        A confirmation line with current queue estimate when available.
    """
    resolved = normalize_repo(repo)
    token = load_token()
    if not token:
        raise ValueError(
            "ZREAD_TOKEN is not set; set it (or create ~/.zread_token) to "
            "submit a repo for indexing"
        )
    lang_value = resolve_lang(None)
    client = ZreadClient(
        lang=lang_value, token=token, http=runtime.zread_http(lang_value)
    )
    await client.submit(resolved)
    eta: dict = {}
    try:
        eta = await client.eta()
    except Exception:
        pass
    message = f"Submitted {resolved} for indexing."
    if isinstance(eta, dict):
        backlog = eta.get("backlog")
        estimate = eta.get("estimate_minutes")
        if backlog is not None:
            message += f" Queue: {backlog} ahead"
            message += f" (~{estimate} min ETA)" if estimate is not None else "."
    return message


def register(mcp: FastMCP) -> None:
    """Attach the Zread tools to a FastMCP server."""
    for fn in (
        zread_structure,
        zread_contents,
        zread_ask,
        zread_search,
        zread_stat,
        zread_find,
        zread_top,
        zread_rand,
        zread_cp,
        zread_refresh,
        zread_submit,
    ):
        mcp.tool()(fn)
