import asyncio
import json

import httpx
import pytest

from repowiki.mcp.runtime import Runtime
from repowiki.services.codewiki.client import CodeWikiClient
from repowiki.services.deepwiki.devin import DevinClient
from repowiki.services.zread.client import ZreadClient


def run_async(coro):
    return asyncio.run(coro)


def test_cached_hits_and_expires_with_clock():
    now = [100.0]
    rt = Runtime(ttl=10.0, clock=lambda: now[0])
    calls = {"n": 0}

    async def loader():
        calls["n"] += 1
        return f"v{calls['n']}"

    assert run_async(rt.cached("k", loader)) == "v1"
    assert run_async(rt.cached("k", loader)) == "v1"
    assert calls["n"] == 1

    now[0] += 10.0
    assert run_async(rt.cached("k", loader)) == "v2"
    assert calls["n"] == 2


def test_cache_disabled_when_ttl_zero():
    rt = Runtime(ttl=0)
    calls = {"n": 0}

    async def loader():
        calls["n"] += 1
        return calls["n"]

    assert run_async(rt.cached("k", loader)) == 1
    assert run_async(rt.cached("k", loader)) == 2


def test_env_ttl(monkeypatch):
    monkeypatch.setenv("REPOWIKI_MCP_CACHE_TTL", "42")
    assert Runtime().ttl == 42.0
    monkeypatch.setenv("REPOWIKI_MCP_CACHE_TTL", "junk")
    assert Runtime().ttl == 300.0
    monkeypatch.setenv("REPOWIKI_MCP_CACHE_TTL", "0")
    assert Runtime().ttl == 0.0


def test_shared_http_reuses_client_and_replaces_closed():
    rt = Runtime()
    a = rt.shared_http("svc", timeout=5.0)
    b = rt.shared_http("svc", timeout=5.0)
    assert a is b
    run_async(a.aclose())
    c = rt.shared_http("svc", timeout=5.0)
    assert c is not a
    run_async(c.aclose())


def test_service_http_helpers_share_clients():
    rt = Runtime()
    assert rt.zread_http("zh") is rt.zread_http("zh")
    assert rt.zread_http("zh") is not rt.zread_http("en")
    assert rt.codewiki_http() is rt.codewiki_http()
    assert rt.devin_kwargs()["http"] is rt.devin_kwargs()["http"]
    run_async(rt.aclose())


def test_deepwiki_call_reuses_session_and_reconnects_on_error():
    rt = Runtime()

    class FakeClient:
        instances: list = []
        fail = False

        def __init__(self):
            type(self).instances.append(self)
            self.opened = 0
            self.closed = 0

        async def open(self):
            self.opened += 1

        async def close(self):
            self.closed += 1

        async def call(self):
            if type(self).fail:
                raise RuntimeError("boom")
            return "ok"

    async def go():
        assert await rt.deepwiki_call(FakeClient, lambda c: c.call()) == "ok"
        assert await rt.deepwiki_call(FakeClient, lambda c: c.call()) == "ok"
        assert len(FakeClient.instances) == 1
        assert FakeClient.instances[0].opened == 1

        FakeClient.fail = True
        with pytest.raises(RuntimeError):
            await rt.deepwiki_call(FakeClient, lambda c: c.call())
        assert FakeClient.instances[0].closed == 1
        FakeClient.fail = False
        assert await rt.deepwiki_call(FakeClient, lambda c: c.call()) == "ok"
        assert len(FakeClient.instances) == 2

    run_async(go())


def test_zread_uses_injected_shared_http_without_closing_it():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"code": 0, "data": {"repo_id": "r1"}})

    async def go():
        shared = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = ZreadClient(http=shared)
        info = await client.repo_info("o/r")
        assert info["repo_id"] == "r1"
        assert calls == ["https://zread.ai/api/v1/repo/github/o/r"]
        assert not shared.is_closed
        await shared.aclose()

    run_async(go())


def test_devin_uses_injected_http_without_closing_it():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"indices": []})

    async def go():
        shared = httpx.AsyncClient(
            base_url="https://api.devin.ai", transport=httpx.MockTransport(handler)
        )
        client = DevinClient(http=shared)
        assert await client.list_public_indexes("o/r") == {"indices": []}
        assert calls == ["https://api.devin.ai/ada/list_public_indexes?search_repo=o%2Fr"]
        assert not shared.is_closed
        await shared.aclose()

    run_async(go())


def test_codewiki_uses_injected_http_without_closing_it(monkeypatch, tmp_path):
    seen = []

    inner = json.dumps([[["o/r", "sha"], []]])
    frame = ["wrb.fr", "VSX6ub", inner, None, None, None, "generic"]
    rpc_body = ")]}'\n" + json.dumps([frame])
    html = (
        "<html><script>window.WIZ_global_data = "
        '{"cfb2h":"boq_test_x","FdrFJe":"-12345"};</script></html>'
    )

    def handler(request):
        seen.append(str(request.url))
        if "batchexecute" in str(request.url):
            return httpx.Response(200, text=rpc_body)
        return httpx.Response(200, text=html)

    monkeypatch.setenv("CODEWIKI_CACHE_DIR", str(tmp_path))

    async def go():
        shared = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = CodeWikiClient(http=shared)
        wiki = await client.read_wiki("o/r")
        assert wiki.repo_slug == "o/r"
        assert any("batchexecute" in u for u in seen)
        assert not shared.is_closed
        await shared.aclose()

    run_async(go())
