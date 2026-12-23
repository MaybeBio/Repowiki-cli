from repowiki.mcp.server import SERVER_NAME, create_server
from repowiki.shared.async_ import run_async

EXPECTED = {
    "deepwiki_structure", "deepwiki_contents", "deepwiki_ask", "deepwiki_stat",
    "deepwiki_list", "deepwiki_status", "deepwiki_get",
    "zread_structure", "zread_contents", "zread_ask", "zread_search", "zread_stat",
    "zread_find", "zread_top", "zread_rand",
    "zread_cp", "zread_refresh", "zread_submit",
    "deepwiki_warm", "deepwiki_cp",
    "codewiki_structure", "codewiki_contents", "codewiki_ask", "codewiki_stat",
    "codewiki_cp",
}

def test_server_name_and_all_tools_registered():
    mcp = create_server()
    assert mcp.name == SERVER_NAME
    tools = run_async(mcp.list_tools())
    assert {t.name for t in tools} == EXPECTED

def test_deepwiki_ask_schema_has_optional_mode():
    mcp = create_server()
    tools = {t.name: t for t in run_async(mcp.list_tools())}
    schema = tools["deepwiki_ask"].inputSchema
    assert schema["required"] == ["repo", "question"]
    assert "mode" in schema["properties"]

def test_creating_server_prints_nothing_to_stdout(capsys):
    create_server()
    run_async(create_server().list_tools())
    assert capsys.readouterr().out == ""

def test_tools_have_docstrings():
    mcp = create_server()
    for t in run_async(mcp.list_tools()):
        assert t.description and len(t.description) > 20

def test_configure_logging_emits_errors_to_stderr(capsys):
    import logging

    from repowiki.mcp.server import _QUIET_LOGGERS, _configure_logging

    root = logging.getLogger()
    saved_root = (root.level, list(root.handlers))
    saved_loggers = {
        name: (
            logging.getLogger(name).level,
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).propagate,
        )
        for name in _QUIET_LOGGERS
    }
    try:
        _configure_logging()
        logging.getLogger("mcp").error("boom")
        captured = capsys.readouterr()
        assert "boom" in captured.err
        assert captured.out == ""
    finally:
        root.setLevel(saved_root[0])
        root.handlers[:] = saved_root[1]
        for name, (level, handlers, propagate) in saved_loggers.items():
            logger = logging.getLogger(name)
            logger.setLevel(level)
            logger.handlers[:] = handlers
            logger.propagate = propagate
