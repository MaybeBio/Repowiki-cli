import asyncio

import pytest

from repowiki.shared.model import Answer, Reference


def run_async(coro):
    return asyncio.run(coro)


class FakeDeepWikiClient:
    calls: list = []
    structure_text = "# Structure\n- Intro\n- API"
    contents_text = "# Page: Intro\nintro body\n# Page: API\napi body"
    ask_answer = Answer(body="hi", references=[Reference("o/r: a.py", 1, 2)])

    async def read_wiki_structure(self, repo_name):
        type(self).calls.append(("structure", repo_name))
        return self.structure_text

    async def read_wiki_contents(self, repo_name):
        type(self).calls.append(("contents", repo_name))
        return self.contents_text

    async def ask_question(self, repo_name, question):
        type(self).calls.append(("ask", repo_name, question))
        return self.ask_answer


class FakeDevinClient:
    calls: list = []
    ask_answer = Answer(body="plain text")
    index_entry = None

    def __init__(self, *args, **kwargs):
        pass

    async def ask(self, repos, question, *, mode="fast", context="", timeout=120.0, **kwargs):
        type(self).calls.append(
            {"repos": repos, "question": question, "mode": mode,
             "context": context, "timeout": timeout}
        )
        return self.ask_answer

    async def repo_index(self, repo):
        type(self).calls.append(("repo_index", repo))
        return self.index_entry


@pytest.fixture(autouse=True)
def _structured(monkeypatch):
    from repowiki.mcp.tools import deepwiki as mod

    FakeDeepWikiClient.calls = []
    FakeDevinClient.calls = []
    FakeDevinClient.ask_answer = Answer(body="plain text")
    FakeDevinClient.index_entry = None
    monkeypatch.setattr(mod, "DeepWikiClient", FakeDeepWikiClient)
    monkeypatch.setattr(mod, "DevinClient", FakeDevinClient)


def test_structure_normalizes_url_and_returns_markdown():
    from repowiki.mcp.tools.deepwiki import deepwiki_structure

    out = run_async(deepwiki_structure("https://github.com/o/r"))
    assert FakeDeepWikiClient.calls == [("structure", "o/r")]
    assert out == FakeDeepWikiClient.structure_text


def test_contents_filters_page():
    from repowiki.mcp.tools.deepwiki import deepwiki_contents

    out = run_async(deepwiki_contents("o/r", page="API"))
    assert FakeDeepWikiClient.calls == [("contents", "o/r")]
    assert "api body" in out
    assert "intro body" not in out


def test_contents_unknown_page_raises_valueerror():
    from repowiki.mcp.tools.deepwiki import deepwiki_contents

    with pytest.raises(ValueError, match="Nope") as exc_info:
        run_async(deepwiki_contents("o/r", page="Nope"))
    assert "Intro" in str(exc_info.value)


def test_ask_default_uses_mcp_backend(monkeypatch):
    from repowiki.mcp.tools import deepwiki as mod

    class ExplodingDevin:
        def __init__(self, *args, **kwargs):
            raise AssertionError("DevinClient must not be used for default ask")

    monkeypatch.setattr(mod, "DevinClient", ExplodingDevin)
    out = run_async(mod.deepwiki_ask("o/r", "what?"))
    assert FakeDeepWikiClient.calls == [("ask", "o/r", "what?")]
    assert "hi" in out
    assert "a.py" in out


def test_ask_reverse_flags_use_devin():
    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    run_async(
        deepwiki_ask(
            "o/r", "q?", mode="deep", context="ctx",
            extra_repos=["https://github.com/x/y"], timeout=30,
        )
    )
    call = FakeDevinClient.calls[-1]
    assert call["repos"] == ["o/r", "x/y"]
    assert call["question"] == "q?"
    assert call["mode"] == "deep"
    assert call["context"] == "ctx"
    assert call["timeout"] == 30.0


def test_ask_codemap_non_codemap_body_kept():
    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    out = run_async(deepwiki_ask("o/r", "q?", mode="codemap"))
    assert out == "plain text"


def test_ask_codemap_valid_json_body_is_rendered_as_markdown():
    import json

    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    FakeDevinClient.ask_answer = Answer(
        body=json.dumps(
            {
                "title": "Auth flow",
                "description": "How login works",
                "metadata": {"totalGenerationDurationMs": 1500},
                "traces": [
                    {"id": 1, "title": "Startup", "traceGuide": "Starts here"},
                ],
            }
        )
    )
    out = run_async(deepwiki_ask("o/r", "q?", mode="codemap"))
    assert "# Auth flow" in out
    assert "How login works" in out
    assert "## 1. Startup" in out
    assert "Starts here" in out
    assert '"traces"' not in out


def test_ask_sources_flag_routes_to_devin():
    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    run_async(deepwiki_ask("o/r", "q?", sources=True))
    assert FakeDeepWikiClient.calls == []
    call = FakeDevinClient.calls[-1]
    assert call["repos"] == ["o/r"]
    assert call["question"] == "q?"
    assert call["mode"] == "fast"


def test_ask_rejects_blank_question_and_bad_mode_and_timeout():
    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    with pytest.raises(ValueError):
        run_async(deepwiki_ask("o/r", "   "))
    with pytest.raises(ValueError):
        run_async(deepwiki_ask("o/r", "q?", mode="bogus"))
    with pytest.raises(ValueError, match="timeout"):
        run_async(deepwiki_ask("o/r", "q?", timeout=0))
    with pytest.raises(ValueError, match="timeout"):
        run_async(deepwiki_ask("o/r", "q?", timeout=-5))
    assert FakeDeepWikiClient.calls == []
    assert FakeDevinClient.calls == []


def test_stat_formats_entry():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {
        "repo_name": "o/r",
        "id": "x/ID/abc123::main",
        "last_modified": "2026-01-01",
        "language": "Python",
        "stargazers_count": 5,
    }
    out = run_async(deepwiki_stat("https://github.com/o/r"))
    assert ("repo_index", "o/r") in FakeDevinClient.calls
    assert "- repo: o/r" in out
    assert "- commit: abc123" in out
    assert "- last_indexed: 2026-01-01" in out
    assert "- language: Python" in out
    assert "- stargazers_count: 5" in out


def test_stat_missing_raises():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = None
    with pytest.raises(Exception, match="No DeepWiki index entry"):
        run_async(deepwiki_stat("o/r"))


def test_stat_empty_entry_is_no_data():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {}
    assert run_async(deepwiki_stat("o/r")) == "No data."


def test_stat_omits_empty_string_fields():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {
        "repo_name": "o/r",
        "language": "",
        "description": "   ",
        "last_modified": "",
        "topics": [],
    }
    out = run_async(deepwiki_stat("o/r"))
    assert "- repo: o/r" in out
    assert "language:" not in out
    assert "description:" not in out
    assert "last_indexed:" not in out
    assert "topics:" not in out


def test_stat_topics_are_comma_joined():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {"topics": ["a", "b"]}
    assert "- topics: a, b" in run_async(deepwiki_stat("o/r"))


def test_register_attaches_tools():
    from repowiki.mcp.tools.deepwiki import register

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
        "deepwiki_structure", "deepwiki_contents",
        "deepwiki_ask", "deepwiki_stat",
    }


def test_stat_repo_index_is_cached_for_repeat_calls():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {"repo_name": "o/r", "id": "x/y/abc"}
    first = run_async(deepwiki_stat("o/r"))
    second = run_async(deepwiki_stat("o/r"))
    assert first == second
    assert FakeDevinClient.calls.count(("repo_index", "o/r")) == 1
