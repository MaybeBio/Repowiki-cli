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
    get_answer = Answer(body="old answer")
    index_entry = None
    indexing_status = {"status": "success"}
    list_result = {"indices": []}
    head = {"sha": "abcdef1234567", "when": "2026-01-01T00:00:00Z"}

    def __init__(self, *args, **kwargs):
        pass

    async def ask(
        self, repos, question, *, mode="fast", query_id=None,
        generate_summary=True, context="", timeout=120.0, **kwargs,
    ):
        type(self).calls.append(
            {"repos": repos, "question": question, "mode": mode,
             "query_id": query_id, "generate_summary": generate_summary,
             "context": context, "timeout": timeout}
        )
        return self.ask_answer

    async def repo_index(self, repo):
        type(self).calls.append(("repo_index", repo))
        return self.index_entry

    async def list_public_indexes(self, search):
        type(self).calls.append(("list", search))
        return self.list_result

    async def public_repo_indexing_status(self, repo):
        type(self).calls.append(("status", repo))
        return self.indexing_status

    async def get_query(self, query_id):
        type(self).calls.append(("get", query_id))
        return self.get_answer

    async def github_head(self, repo):
        type(self).calls.append(("github_head", repo))
        return self.head

    async def warm_public_repo(self, repo):
        type(self).calls.append(("warm", repo))
        return {"status": "OK"}


@pytest.fixture(autouse=True)
def _structured(monkeypatch):
    from repowiki.mcp.tools import deepwiki as mod

    FakeDeepWikiClient.calls = []
    FakeDevinClient.calls = []
    FakeDevinClient.ask_answer = Answer(body="plain text")
    FakeDevinClient.get_answer = Answer(body="old answer")
    FakeDevinClient.index_entry = None
    FakeDevinClient.indexing_status = {"status": "success"}
    FakeDevinClient.list_result = {"indices": []}
    FakeDevinClient.head = {"sha": "abcdef1234567", "when": "2026-01-01T00:00:00Z"}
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
        "deepwiki_list", "deepwiki_status", "deepwiki_get",
        "deepwiki_warm", "deepwiki_cp",
    }


def test_stat_repo_index_is_cached_for_repeat_calls():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {"repo_name": "o/r", "id": "x/y/abc"}
    first = run_async(deepwiki_stat("o/r"))
    second = run_async(deepwiki_stat("o/r"))
    assert first == second
    assert FakeDevinClient.calls.count(("repo_index", "o/r")) == 1


def test_list_formats_indexed_repos_and_validates():
    from repowiki.mcp.tools.deepwiki import deepwiki_list

    FakeDevinClient.list_result = {
        "indices": [
            {"repo_name": "o/r", "language": "Python", "stargazers_count": 5}
        ]
    }
    out = run_async(deepwiki_list("react"))
    assert ("list", "react") in FakeDevinClient.calls
    assert "- o/r (Python, 5 stars)" in out

    with pytest.raises(ValueError, match="search"):
        run_async(deepwiki_list("   "))


def test_status_returns_line():
    from repowiki.mcp.tools.deepwiki import deepwiki_status

    out = run_async(deepwiki_status("https://github.com/o/r"))
    assert ("status", "o/r") in FakeDevinClient.calls
    assert out == "o/r: success"


def test_get_formats_answer_and_supports_mermaid():
    import json

    from repowiki.mcp.tools.deepwiki import deepwiki_get

    out = run_async(deepwiki_get("q1"))
    assert ("get", "q1") in FakeDevinClient.calls
    assert out == "old answer"

    FakeDevinClient.get_answer = Answer(
        body=json.dumps(
            {
                "title": "Flow",
                "traces": [{"id": 1, "title": "Startup", "path": "a.py"}],
            }
        )
    )
    mermaid_out = run_async(deepwiki_get("q2", mermaid=True))
    assert "flowchart" in mermaid_out

    with pytest.raises(ValueError, match="query_id"):
        run_async(deepwiki_get("  "))


def test_stat_stale_appends_verdict():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    FakeDevinClient.index_entry = {"repo_name": "o/r", "id": "x/y/abcdef"}
    out = run_async(deepwiki_stat("o/r", stale=True))
    assert ("github_head", "o/r") in FakeDevinClient.calls
    assert "up-to-date" in out


def test_ask_query_id_and_trace_flags_route_to_devin():
    from repowiki.shared.model import ToolCall

    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    FakeDevinClient.ask_answer = Answer(
        body="answer", reasoning="because", tool_calls=[ToolCall("search")]
    )
    out = run_async(
        deepwiki_ask(
            "o/r", "q?", query_id="q1", show_reasoning=True,
            show_tools=True, no_summary=True,
        )
    )
    call = FakeDevinClient.calls[-1]
    assert call["query_id"] == "q1"
    assert call["generate_summary"] is False
    assert "## Reasoning" in out
    assert "## Tool calls" in out


def test_ask_mermaid_renders_codemap():
    import json

    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    FakeDevinClient.ask_answer = Answer(
        body=json.dumps(
            {"traces": [{"id": 1, "title": "Startup", "path": "a.py"}]}
        )
    )
    out = run_async(deepwiki_ask("o/r", "q?", mode="codemap", mermaid=True))
    assert "flowchart" in out


def test_warm_formats_status():
    from repowiki.mcp.tools.deepwiki import deepwiki_warm

    out = run_async(deepwiki_warm("https://github.com/o/r"))
    assert ("warm", "o/r") in FakeDevinClient.calls
    assert out == "warmed o/r (OK)"


def test_cp_writes_markdown_files(tmp_path):
    from repowiki.mcp.tools.deepwiki import deepwiki_cp

    out = run_async(deepwiki_cp("o/r", str(tmp_path)))
    assert "Exported 2 pages to" in out
    assert (tmp_path / "00-intro.md").exists()
    assert (tmp_path / "01-api.md").exists()
    assert (tmp_path / "llms.txt").exists()
    assert (tmp_path / "README.md").exists()
    assert (tmp_path / "llms-full.txt").exists()


def test_contents_accepts_numbered_titles_from_structure():
    from repowiki.mcp.tools.deepwiki import deepwiki_contents

    out = run_async(deepwiki_contents("o/r", page="1. Intro"))
    assert "intro body" in out
    assert "api body" not in out


def test_stat_stale_falls_back_when_github_fails():
    from repowiki.mcp.tools.deepwiki import deepwiki_stat

    class _Failing(FakeDevinClient):
        async def github_head(self, repo):
            raise RuntimeError("GitHub API returned HTTP 403")

    from repowiki.mcp.tools import deepwiki as mod

    orig = mod.DevinClient
    mod.DevinClient = _Failing
    try:
        FakeDevinClient.index_entry = {"repo_name": "o/r", "id": "x/y/abcdef"}
        out = run_async(deepwiki_stat("o/r", stale=True))
    finally:
        mod.DevinClient = orig
    assert "- repo: o/r" in out
    assert "Could not fetch GitHub HEAD" in out
    assert "403" in out


def test_ask_appends_query_id_for_reverse_and_search_link():
    from repowiki.mcp.tools.deepwiki import deepwiki_ask

    FakeDevinClient.ask_answer = Answer(body="answer", query_id="qid-123")
    out = run_async(deepwiki_ask("o/r", "q?", mode="fast"))
    assert out.endswith("query_id: qid-123")

    out2 = run_async(deepwiki_ask("o/r", "q?", mode="fast", include_query_id=False))
    assert "query_id:" not in out2

    FakeDeepWikiClient.ask_answer = Answer(
        body="ans\n\nView this search on DeepWiki: https://deepwiki.com/search/9fcdb760-f983-49a3-98bc-8333fb3b56de"
    )
    out3 = run_async(deepwiki_ask("o/r", "q?"))
    assert "query_id: 9fcdb760-f983-49a3-98bc-8333fb3b56de" in out3


def test_contents_max_chars_truncates_and_validates():
    from repowiki.mcp.tools.deepwiki import deepwiki_contents

    out = run_async(deepwiki_contents("o/r", max_chars=10))
    assert out.startswith("# Page: In")
    assert "truncated: showing 10 of 45 chars" in out

    with pytest.raises(ValueError, match="max_chars"):
        run_async(deepwiki_contents("o/r", max_chars=0))
