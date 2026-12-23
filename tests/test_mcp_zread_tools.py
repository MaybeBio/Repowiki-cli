import asyncio

import pytest

from repowiki.services.zread.client import ZreadNotFoundError
from repowiki.services.zread.flight import Page


def run_async(coro):
    return asyncio.run(coro)


class FakeZreadClient:
    instances: list = []
    calls: list = []
    outline_pages: list = []
    repo_info_data: dict = {}
    page_text = "page body"
    read_file_text = "file body"
    ask_text = "answer text"
    search_results: list = []

    def __init__(self, *args, **kwargs):
        type(self).instances.append(kwargs)

    async def outline(self, repo):
        type(self).calls.append(("outline", repo))
        return None, type(self).outline_pages

    async def page(self, repo, slug=None):
        type(self).calls.append(("page", repo, slug))
        return type(self).page_text

    async def repo_info(self, repo):
        type(self).calls.append(("repo_info", repo))
        return type(self).repo_info_data

    async def read_file(self, repo_id, path, start=None, end=None):
        type(self).calls.append(("read_file", repo_id, path, start, end))
        return type(self).read_file_text

    async def ask(self, repo, question):
        type(self).calls.append(("ask", repo, question))
        return type(self).ask_text

    async def search_wiki(self, repo, query):
        type(self).calls.append(("search_wiki", repo, query))
        return type(self).search_results


@pytest.fixture(autouse=True)
def _structured(monkeypatch):
    from repowiki.mcp.tools import zread as mod

    FakeZreadClient.instances = []
    FakeZreadClient.calls = []
    FakeZreadClient.outline_pages = []
    FakeZreadClient.repo_info_data = {}
    FakeZreadClient.page_text = "page body"
    FakeZreadClient.read_file_text = "file body"
    FakeZreadClient.ask_text = "answer text"
    FakeZreadClient.search_results = []
    monkeypatch.setattr(mod, "ZreadClient", FakeZreadClient)
    monkeypatch.setattr(mod, "load_token", lambda *a, **k: "tok")


def test_structure_formats_pages_and_normalizes_repo():
    from repowiki.mcp.tools.zread import zread_structure

    FakeZreadClient.outline_pages = [
        Page("p0", "a", "A", section="S", order=0),
        Page("p1", "b", "B", order=1),
    ]
    out = run_async(zread_structure("github.com/o/r", lang="zh"))
    assert FakeZreadClient.instances[-1]["lang"] == "zh"
    assert ("outline", "o/r") in FakeZreadClient.calls
    assert "00  S/A  (a)" in out
    assert "01  B  (b)" in out


def test_contents_slug_and_file_conflict_raises():
    from repowiki.mcp.tools.zread import zread_contents

    with pytest.raises(ValueError):
        run_async(zread_contents("o/r", slug="a", file="a.py"))
    assert FakeZreadClient.instances == []


def test_contents_file_reads_repo_id_and_passes_lines():
    from repowiki.mcp.tools.zread import zread_contents

    FakeZreadClient.repo_info_data = {"repo_id": "r1"}
    out = run_async(zread_contents("o/r", file="a.py", start=10, end=20))
    assert ("repo_info", "o/r") in FakeZreadClient.calls
    assert ("read_file", "r1", "a.py", 10, 20) in FakeZreadClient.calls
    assert out == "file body"


def test_contents_file_missing_repo_id_raises():
    from repowiki.mcp.tools.zread import zread_contents

    FakeZreadClient.repo_info_data = {}
    with pytest.raises(ZreadNotFoundError):
        run_async(zread_contents("o/r", file="a.py"))


def test_contents_page_default_slug():
    from repowiki.mcp.tools.zread import zread_contents

    out = run_async(zread_contents("o/r"))
    assert ("page", "o/r", None) in FakeZreadClient.calls
    assert out == "page body"


def test_contents_whitespace_slug_normalized_to_none():
    from repowiki.mcp.tools.zread import zread_contents

    out = run_async(zread_contents("o/r", slug="  "))
    assert ("page", "o/r", None) in FakeZreadClient.calls
    assert out == "page body"


def test_contents_whitespace_slug_with_file_does_not_conflict():
    from repowiki.mcp.tools.zread import zread_contents

    FakeZreadClient.repo_info_data = {"repo_id": "r1"}
    out = run_async(zread_contents("o/r", slug="  ", file="a.py"))
    assert ("read_file", "r1", "a.py", None, None) in FakeZreadClient.calls
    assert out == "file body"


def test_ask_validates_and_passes_model_and_token():
    from repowiki.mcp.tools.zread import zread_ask

    with pytest.raises(ValueError):
        run_async(zread_ask("o/r", "   "))
    assert FakeZreadClient.instances == []

    out = run_async(zread_ask("o/r", "what?", model="m", lang="en"))
    assert out == "answer text"
    created = FakeZreadClient.instances[-1]
    assert created["lang"] == "en"
    assert created["model"] == "m"
    assert created["token"] == "tok"
    assert created["http"] is not None
    assert ("ask", "o/r", "what?") in FakeZreadClient.calls


def test_search_formats_matches_and_empty():
    from repowiki.mcp.tools.zread import zread_search

    FakeZreadClient.search_results = [
        {"title": "Hi", "slug": "hi", "matches": [{"highlight": "<b>hi</b>  there"}]},
    ]
    out = run_async(zread_search("o/r", "hi"))
    assert "## Hi  (hi)" in out
    assert "- hi there" in out
    assert not out.endswith("\n")

    FakeZreadClient.search_results = []
    assert run_async(zread_search("o/r", "hi")) == "No results."


def test_search_rejects_blank_query_without_client():
    from repowiki.mcp.tools.zread import zread_search

    with pytest.raises(ValueError, match="query"):
        run_async(zread_search("o/r", ""))
    with pytest.raises(ValueError, match="query"):
        run_async(zread_search("o/r", "   "))
    assert FakeZreadClient.instances == []
    assert FakeZreadClient.calls == []


def test_stat_formats_dict_and_empty():
    from repowiki.mcp.tools.zread import zread_stat

    FakeZreadClient.repo_info_data = {
        "repo_id": "r1",
        "last_commit": {"hash": "abc", "when": 123},
    }
    out = run_async(zread_stat("o/r"))
    assert "- repo_id: r1" in out
    assert "- last_commit: {'hash': 'abc', 'when': 123}" in out

    from repowiki.mcp.runtime import runtime

    runtime.clear()  # simulate TTL expiry
    FakeZreadClient.repo_info_data = {}
    assert run_async(zread_stat("o/r")) == "No data."


def test_register_attaches_tools():
    from repowiki.mcp.tools.zread import register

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
        "zread_structure", "zread_contents", "zread_ask",
        "zread_search", "zread_stat",
    }


def test_structure_outline_is_cached_for_repeat_calls():
    from repowiki.mcp.tools.zread import zread_structure

    FakeZreadClient.outline_pages = [Page("p0", "a", "A", order=0)]
    first = run_async(zread_structure("o/r"))
    second = run_async(zread_structure("o/r"))
    assert first == second
    assert FakeZreadClient.calls.count(("outline", "o/r")) == 1


def test_stat_repo_info_is_cached_for_repeat_calls():
    from repowiki.mcp.tools.zread import zread_stat

    FakeZreadClient.repo_info_data = {"repo_id": "r1"}
    run_async(zread_stat("o/r"))
    run_async(zread_stat("o/r"))
    assert FakeZreadClient.calls.count(("repo_info", "o/r")) == 1
