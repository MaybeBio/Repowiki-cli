import asyncio

import pytest

from repowiki.services.codewiki.wiki import Section, Wiki


def run_async(coro):
    return asyncio.run(coro)


class FakeCodeWikiClient:
    calls: list = []
    wiki = None
    answer = "answer text"
    head = {"sha": "abcdef0123", "when": "2026-01-01"}

    def __init__(self, *args, **kwargs):
        pass

    async def read_wiki(self, repo):
        type(self).calls.append(("read_wiki", repo))
        return type(self).wiki

    async def ask(self, repo, question):
        type(self).calls.append(("ask", repo, question))
        return type(self).answer

    async def github_head(self, repo):
        type(self).calls.append(("github_head", repo))
        return type(self).head


@pytest.fixture(autouse=True)
def _fake_client(monkeypatch):
    from repowiki.mcp.tools import codewiki as mod

    FakeCodeWikiClient.calls = []
    FakeCodeWikiClient.wiki = Wiki(
        repo_slug="o/r",
        commit_sha="abc",
        sections=[Section("Intro", 1, "# Intro\n\nhi")],
    )
    FakeCodeWikiClient.answer = "answer text"
    FakeCodeWikiClient.head = {"sha": "abcdef0123", "when": "2026-01-01"}
    monkeypatch.setattr(mod, "CodeWikiClient", FakeCodeWikiClient)


def test_structure_normalizes_repo_and_calls_render_structure(monkeypatch):
    from repowiki.mcp.tools import codewiki as mod

    rendered_from = {}

    def fake_render_structure(wiki):
        rendered_from["wiki"] = wiki
        return "<structure>"

    monkeypatch.setattr(mod, "render_structure", fake_render_structure)
    out = run_async(mod.codewiki_structure("https://github.com/o/r"))
    assert FakeCodeWikiClient.calls == [("read_wiki", "o/r")]
    assert rendered_from["wiki"] is FakeCodeWikiClient.wiki
    assert out == "<structure>"


def test_contents_page_and_full():
    from repowiki.mcp.tools.codewiki import codewiki_contents

    page_out = run_async(codewiki_contents("o/r", page="Intro"))
    assert FakeCodeWikiClient.calls == [("read_wiki", "o/r")]
    assert "hi" in page_out
    assert page_out.startswith("# Intro")

    FakeCodeWikiClient.calls = []
    full_out = run_async(codewiki_contents("o/r"))
    assert FakeCodeWikiClient.calls == []  # served from the TTL cache
    assert "# o/r (commit abc)" in full_out
    assert "hi" in full_out

    FakeCodeWikiClient.calls = []
    blank_out = run_async(codewiki_contents("o/r", page="   "))
    assert FakeCodeWikiClient.calls == []
    assert "hi" in blank_out


def test_contents_unknown_page_raises_valueerror():
    from repowiki.mcp.tools.codewiki import codewiki_contents

    with pytest.raises(ValueError, match="Page 'Nope' not found") as exc_info:
        run_async(codewiki_contents("o/r", page="Nope"))
    assert "Intro" in str(exc_info.value)


def test_ask_validates_question_and_returns_text():
    from repowiki.mcp.tools.codewiki import codewiki_ask

    with pytest.raises(ValueError, match="question must not be empty"):
        run_async(codewiki_ask("o/r", "   "))
    assert FakeCodeWikiClient.calls == []

    out = run_async(codewiki_ask("https://github.com/o/r", "what?"))
    assert FakeCodeWikiClient.calls == [("ask", "o/r", "what?")]
    assert out == "answer text"


def test_stat_commit_and_empty_commit():
    from repowiki.mcp.tools.codewiki import codewiki_stat

    out = run_async(codewiki_stat("https://github.com/o/r"))
    assert FakeCodeWikiClient.calls == [("read_wiki", "o/r")]
    assert out == "- commit: abc"

    from repowiki.mcp.runtime import runtime

    runtime.clear()  # simulate TTL expiry
    FakeCodeWikiClient.wiki = Wiki(repo_slug="o/r", commit_sha="", sections=[])
    assert run_async(codewiki_stat("o/r")) == "No data."


def test_register_attaches_tools():
    from repowiki.mcp.tools.codewiki import register

    class FakeMCP:
        def __init__(self):
            self.tools = []

        def tool(self):
            def deco(fn):
                self.tools.append(fn)
                return fn

            return deco

    mcp = FakeMCP()
    register(mcp)
    names = {fn.__name__ for fn in mcp.tools}
    assert names == {
        "codewiki_structure",
        "codewiki_contents",
        "codewiki_ask",
        "codewiki_stat",
        "codewiki_cp",
    }


def test_stat_stale_appends_verdict():
    from repowiki.mcp.tools.codewiki import codewiki_stat

    out = run_async(codewiki_stat("o/r", stale=True))
    assert ("github_head", "o/r") in FakeCodeWikiClient.calls
    assert "up-to-date" in out


def test_cp_writes_markdown_files(tmp_path):
    from repowiki.mcp.tools.codewiki import codewiki_cp

    out = run_async(codewiki_cp("o/r", str(tmp_path)))
    assert "Exported 1 pages to" in out
    assert (tmp_path / "00-intro.md").exists()
    assert (tmp_path / "llms.txt").exists()
    assert (tmp_path / "llms-full.txt").exists()


def test_stat_stale_falls_back_when_github_fails():
    from repowiki.mcp.tools.codewiki import codewiki_stat

    class _Failing(FakeCodeWikiClient):
        async def github_head(self, repo):
            raise RuntimeError("GitHub API returned HTTP 403")

    from repowiki.mcp.tools import codewiki as mod

    orig = mod.CodeWikiClient
    mod.CodeWikiClient = _Failing
    try:
        out = run_async(codewiki_stat("o/r", stale=True))
    finally:
        mod.CodeWikiClient = orig
    assert "- commit: abc" in out
    assert "Could not fetch GitHub HEAD" in out
    assert "403" in out


def test_contents_max_chars_and_code_wiki_timeout(monkeypatch):
    from repowiki.mcp.tools import codewiki as mod

    out = run_async(mod.codewiki_contents("o/r", max_chars=12))
    assert "truncated: showing 12 of" in out

    with pytest.raises(ValueError, match="max_chars"):
        run_async(mod.codewiki_contents("o/r", max_chars=-1))

    class _SlowClient(FakeCodeWikiClient):
        async def read_wiki(self, repo):
            await asyncio.sleep(1)
            return type(self).wiki

    monkeypatch.setattr(mod, "CodeWikiClient", _SlowClient)
    monkeypatch.setenv("REPOWIKI_MCP_CODEWIKI_TIMEOUT", "0.05")
    from repowiki.mcp.runtime import runtime

    runtime.clear()
    with pytest.raises(TimeoutError, match="timed out after 0.05s"):
        run_async(mod.codewiki_structure("o/r"))
