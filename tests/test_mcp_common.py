import pytest
from repowiki.mcp.common import (
    require_nonempty,
    require_question,
    resolve_lang,
    resolve_model,
    resolve_timeout,
)

def test_resolve_lang_default_and_env(monkeypatch):
    monkeypatch.delenv("ZREAD_LANG", raising=False)
    assert resolve_lang(None) == "en"
    monkeypatch.setenv("ZREAD_LANG", "zh")
    assert resolve_lang(None) == "zh"
    assert resolve_lang("en") == "en"   # explicit wins

def test_resolve_model_explicit_env_none(monkeypatch):
    monkeypatch.delenv("ZREAD_MODEL", raising=False)
    assert resolve_model(None) is None
    monkeypatch.setenv("ZREAD_MODEL", "m-env")
    assert resolve_model(None) == "m-env"
    assert resolve_model("m-exp") == "m-exp"

def test_resolve_timeout(monkeypatch):
    monkeypatch.delenv("DEEPWIKI_TIMEOUT", raising=False)
    assert resolve_timeout("fast", None) == 120.0
    assert resolve_timeout("deep", None) == 300.0
    assert resolve_timeout("deep", 45.0) == 45.0
    monkeypatch.setenv("DEEPWIKI_TIMEOUT", "77")
    assert resolve_timeout("fast", None) == 77.0
    monkeypatch.setenv("DEEPWIKI_TIMEOUT", "junk")
    assert resolve_timeout("fast", None) == 120.0

def test_require_question_rejects_blank():
    require_question("why?")
    with pytest.raises(ValueError, match="question must not be empty"):
        require_question("   ")


def test_require_nonempty_rejects_blank_with_name():
    require_nonempty("ok", "query")
    with pytest.raises(ValueError, match="query must not be empty"):
        require_nonempty("   ", "query")
    with pytest.raises(ValueError, match="query must not be empty"):
        require_nonempty("", "query")
