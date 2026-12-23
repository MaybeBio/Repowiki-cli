import pytest


@pytest.fixture(autouse=True)
def _reset_mcp_runtime():
    """Ensure MCP shared caches/clients never leak between tests."""
    try:
        from repowiki.mcp.runtime import runtime
    except Exception:
        yield
        return
    runtime.clear()
    yield
    runtime.clear()
