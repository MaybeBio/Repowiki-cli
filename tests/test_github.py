import asyncio

import httpx

from repowiki.shared.github import fetch_github_head


def run_async(coro):
    return asyncio.run(coro)


def test_fetch_github_head_uses_github_token(monkeypatch):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        seen["accept"] = request.headers.get("Accept")
        return httpx.Response(
            200,
            json={"sha": "abc123", "commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}},
        )

    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")

    async def go():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ) as client:
            return await fetch_github_head(client, "o", "r")

    head = run_async(go())
    assert head == {"sha": "abc123", "when": "2026-01-01T00:00:00Z"}
    assert seen["auth"] == "Bearer ghp_test"
    assert seen["accept"] == "application/vnd.github+json"


def test_fetch_github_head_without_token_sends_no_auth(monkeypatch):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"sha": "abc", "commit": {}})

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)

    async def go():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ) as client:
            return await fetch_github_head(client, "o", "r")

    run_async(go())
    assert seen["auth"] is None
