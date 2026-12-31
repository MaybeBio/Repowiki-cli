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
    find_results: list = []
    top_groups: list = []
    rand_data: dict = {}
    head = {"sha": "abcdef0123456789", "when": "2026-01-01T00:00:00Z"}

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

    async def open_talk(self, repo, talk_id=None, parent_message_id=""):
        type(self).calls.append(("open_talk", repo, talk_id, parent_message_id))
        return FakeZreadTalk(talk_id or "t1", parent_message_id or "m1")

    async def search_wiki(self, repo, query):
        type(self).calls.append(("search_wiki", repo, query))
        return type(self).search_results

    async def search_repos(self, query):
        type(self).calls.append(("search_repos", query))
        return type(self).find_results

    async def trending(self):
        type(self).calls.append(("trending",))
        return type(self).top_groups

    async def recommend(self, topic):
        type(self).calls.append(("recommend", topic))
        return type(self).rand_data

    async def github_head(self, repo):
        type(self).calls.append(("github_head", repo))
        return type(self).head

    async def refresh(self, repo):
        type(self).calls.append(("refresh", repo))
        return {"repo_id": "r1", "ok": True}

    async def submit(self, repo):
        type(self).calls.append(("submit", repo))
        return {"ok": True}

    async def eta(self):
        type(self).calls.append(("eta",))
        return {"backlog": 6, "estimate_minutes": 34}


class FakeZreadTalk:
    def __init__(self, talk_id, parent_message_id):
        self.talk_id = talk_id
        self.parent_message_id = parent_message_id

    async def ask(self, question):
        FakeZreadClient.calls.append(("talk_ask", question))
        return FakeZreadClient.ask_text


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
    FakeZreadClient.find_results = []
    FakeZreadClient.top_groups = []
    FakeZreadClient.rand_data = {}
    FakeZreadClient.head = {
        "sha": "abcdef0123456789", "when": "2026-01-01T00:00:00Z"
    }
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
    assert out.startswith("answer text\n\n---\ntalk_id: t1\nparent_message_id: m1")
    created = FakeZreadClient.instances[-1]
    assert created["lang"] == "en"
    assert created["model"] == "m"
    assert created["token"] == "tok"
    assert created["http"] is not None
    assert ("open_talk", "o/r", None, "") in FakeZreadClient.calls
    assert ("talk_ask", "what?") in FakeZreadClient.calls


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
        "zread_search", "zread_stat", "zread_find", "zread_top", "zread_rand",
        "zread_cp", "zread_refresh", "zread_submit",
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


def test_find_formats_repos_and_limit():
    from repowiki.mcp.tools.zread import zread_find

    FakeZreadClient.find_results = [
        {"repo_name": "facebook/react", "language": "JS", "stars": 10},
        {"repo_name": "vuejs/vue"},
    ]
    out = run_async(zread_find("react", limit=1))
    assert ("search_repos", "react") in FakeZreadClient.calls
    assert "- facebook/react (JS, 10 stars)" in out
    assert "vuejs/vue" not in out

    with pytest.raises(ValueError, match="query"):
        run_async(zread_find("   "))
    with pytest.raises(ValueError, match="limit"):
        run_async(zread_find("react", limit=0))


def test_top_formats_groups_and_weeks():
    from repowiki.mcp.tools.zread import zread_top

    FakeZreadClient.top_groups = [
        {"title": "This week", "repos": [{"repo_name": "o/r"}]},
        {"title": "Last week", "repos": [{"repo_name": "x/y"}]},
    ]
    out = run_async(zread_top(weeks=1))
    assert "## This week" in out
    assert "- o/r" in out
    assert "Last week" not in out

    with pytest.raises(ValueError, match="weeks"):
        run_async(zread_top(weeks=0))


def test_rand_formats_recommended_repos():
    from repowiki.mcp.tools.zread import zread_rand

    FakeZreadClient.rand_data = {"repos": [{"full_name": "a/b", "lang": "Rust"}]}
    out = run_async(zread_rand("rust"))
    assert ("recommend", "rust") in FakeZreadClient.calls
    assert "- a/b (Rust)" in out


def test_stat_stale_appends_verdict():
    from repowiki.mcp.tools.zread import zread_stat

    FakeZreadClient.repo_info_data = {"last_commit": {"hash": "abcdef"}}
    out = run_async(zread_stat("o/r", stale=True))
    assert ("github_head", "o/r") in FakeZreadClient.calls
    assert "up-to-date" in out


def test_cp_writes_slug_files(tmp_path):
    from repowiki.mcp.tools.zread import zread_cp

    FakeZreadClient.outline_pages = [
        Page("p0", "a", "A", order=0),
        Page("p1", "b", "B", order=1),
    ]
    out = run_async(zread_cp("o/r", str(tmp_path)))
    assert "Exported 2 pages to" in out
    assert (tmp_path / "a.md").exists()
    assert (tmp_path / "b.md").exists()
    assert (tmp_path / "llms.txt").exists()
    assert ("page", "o/r", "a") in FakeZreadClient.calls
    assert ("page", "o/r", "b") in FakeZreadClient.calls

    with pytest.raises(ValueError, match="concurrency"):
        run_async(zread_cp("o/r", str(tmp_path), concurrency=0))


def test_refresh_returns_line_and_requires_token(monkeypatch):
    from repowiki.mcp.tools import zread as mod

    out = run_async(mod.zread_refresh("https://github.com/o/r"))
    assert ("refresh", "o/r") in FakeZreadClient.calls
    assert out == "Refreshed o/r."

    with monkeypatch.context() as patch:
        patch.setattr(mod, "load_token", lambda *a, **k: None)
        with pytest.raises(ValueError, match="ZREAD_TOKEN"):
            run_async(mod.zread_refresh("o/r"))


def test_submit_requires_token_and_reports_queue(monkeypatch):
    from repowiki.mcp.tools import zread as mod

    with monkeypatch.context() as patch:
        patch.setattr(mod, "load_token", lambda *a, **k: None)
        with pytest.raises(ValueError, match="ZREAD_TOKEN"):
            run_async(mod.zread_submit("o/r"))

    out = run_async(mod.zread_submit("o/r"))
    assert ("submit", "o/r") in FakeZreadClient.calls
    assert "Submitted o/r for indexing." in out
    assert "Queue: 6 ahead" in out
    assert "34 min ETA" in out


def test_search_strips_frontmatter_from_snippets():
    from repowiki.mcp.tools.zread import zread_search

    FakeZreadClient.search_results = [
        {
            "title": "Doc",
            "slug": "doc",
            "matches": [
                {
                    "highlight": "---\nslug: doc\nblog_type: normal\n---\n\nReal snippet"
                }
            ],
        }
    ]
    out = run_async(zread_search("o/r", "real"))
    assert "- Real snippet" in out
    assert "blog_type" not in out


def test_stat_stale_falls_back_when_github_fails():
    from repowiki.mcp.tools.zread import zread_stat

    class _Failing(FakeZreadClient):
        async def github_head(self, repo):
            raise RuntimeError("GitHub API returned HTTP 403")

    from repowiki.mcp.tools import zread as mod

    orig = mod.ZreadClient
    mod.ZreadClient = _Failing
    try:
        FakeZreadClient.repo_info_data = {"last_commit": {"hash": "abcdef"}}
        out = run_async(zread_stat("o/r", stale=True))
    finally:
        mod.ZreadClient = orig
    assert "- last_commit:" in out
    assert "Could not fetch GitHub HEAD" in out
    assert "403" in out


def test_contents_max_chars_truncates_and_validates():
    from repowiki.mcp.tools.zread import zread_contents

    FakeZreadClient.page_text = "x" * 100
    out = run_async(zread_contents("o/r", max_chars=20))
    assert "truncated: showing 20 of 100 chars" in out
    with pytest.raises(ValueError, match="max_chars"):
        run_async(zread_contents("o/r", max_chars=0))


def test_ask_continues_thread_and_can_hide_thread_ids():
    from repowiki.mcp.tools.zread import zread_ask

    out = run_async(
        zread_ask("o/r", "follow?", talk_id="t9", parent_message_id="m8")
    )
    assert ("open_talk", "o/r", "t9", "m8") in FakeZreadClient.calls
    assert out.endswith("talk_id: t9\nparent_message_id: m8")

    out2 = run_async(
        zread_ask(
            "o/r", "follow?", talk_id="t9", parent_message_id="m8",
            include_thread=False,
        )
    )
    assert out2 == "answer text"
    assert "talk_id:" not in out2


def test_ask_rejects_parent_without_talk_id():
    from repowiki.mcp.tools.zread import zread_ask

    with pytest.raises(ValueError, match="parent_message_id"):
        run_async(zread_ask("o/r", "q?", parent_message_id="m1"))
    assert FakeZreadClient.instances == []
