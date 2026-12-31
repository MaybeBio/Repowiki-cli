"""Shared GitHub HEAD lookup and staleness formatting.

Every service's ``stat --stale`` compares its wiki/index commit sha against the
live GitHub HEAD commit, so the lookup and the human verdict live here instead
of three near-identical copies.
"""

from __future__ import annotations

import os

import httpx


class GithubError(Exception):
    """GitHub API returned an error or an unexpected payload."""


def split_repo(repo: str) -> tuple[str, str]:
    owner, name = repo.split("/", 1)
    return owner, name


async def fetch_github_head(client: httpx.AsyncClient, owner: str, name: str) -> dict:
    """GET the HEAD commit for ``owner/name`` and return ``{"sha", "when"}``.

    ``client`` must be created with ``follow_redirects=True`` so renamed repos
    (which 301 to a numeric id) still resolve.
    """
    headers = {"Accept": "application/vnd.github+json"}
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = await client.get(
            f"https://api.github.com/repos/{owner}/{name}/commits/HEAD",
            headers=headers,
        )
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise GithubError(f"GitHub API returned HTTP {exc.response.status_code}") from exc
    try:
        commit = resp.json()
    except ValueError as exc:
        raise GithubError("invalid JSON response from GitHub") from exc
    if not isinstance(commit, dict):
        raise GithubError("unexpected GitHub response")
    committer = commit.get("commit", {}).get("committer") or {}
    when = committer.get("date") if isinstance(committer, dict) else None
    return {"sha": commit.get("sha") or "", "when": when}


def format_stale(info: dict) -> str:
    """Render a staleness verdict from ``{"wiki_sha", "github_sha", "github_when"}``.

    The wiki sha may be a short prefix of the full 40-char GitHub sha, so a wiki
    is current when the GitHub sha ``startswith`` the wiki sha.
    """
    wiki_sha = info.get("wiki_sha") or ""
    github_sha = info.get("github_sha") or ""
    when = info.get("github_when") or ""
    if not github_sha:
        return "Could not fetch GitHub HEAD."
    if not wiki_sha:
        return "No commit sha in the wiki."
    if github_sha.startswith(wiki_sha):
        return f"最新 (up-to-date): {wiki_sha}"
    suffix = f" ({when})" if when else ""
    return f"过期 (stale): wiki {wiki_sha[:7]} != github {github_sha[:7]}{suffix}"


async def fetch_stale(client, repo: str, wiki_sha: str) -> dict:
    """Return a stale-info dict for ``wiki_sha`` vs GitHub HEAD.

    On API errors (e.g. GitHub 403 rate limit) the dict has empty ``github_sha``
    plus an ``error`` field so callers can still show metadata.
    """
    try:
        head = await client.github_head(repo)
    except Exception as exc:
        return {
            "wiki_sha": wiki_sha,
            "github_sha": "",
            "github_when": "",
            "error": str(exc),
        }
    return {
        "wiki_sha": wiki_sha,
        "github_sha": head.get("sha") or "",
        "github_when": head.get("when") or "",
    }


def format_stale_verdict(info: dict) -> str:
    """Render ``format_stale(info)``, appending any error note."""
    text = format_stale(info)
    error = info.get("error")
    return f"{text} ({error})" if error else text
