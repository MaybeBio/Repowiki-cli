# repowiki-mcp

An MCP (Model Context Protocol) server that exposes the read-only wiki backends
of [`repowiki-cli`](../README.md) — **DeepWiki**, **Zread**, and **Google Code
Wiki** — to local agents over stdio.

It ships as part of the `pyrepowiki-cli` package: installing the package
provides both the `repowiki-cli` and the `repowiki-mcp` console scripts.

## Requirements

- Python 3.10+

## Install

Installing `pyrepowiki-cli` already installs the `repowiki-mcp` command:

```bash
pip install pyrepowiki-cli
```

From a source checkout, install the repo package in editable mode:

```bash
pip install -e .
```

The `repowiki-mcp` console script serves MCP over stdio.

## Configure your MCP client

### Claude Code

```bash
claude mcp add repowiki -- repowiki-mcp
```

### VS Code / Copilot

Add to `.vscode/mcp.json`:

```json
{
  "servers": {
    "repowiki": {
      "type": "stdio",
      "command": "repowiki-mcp"
    }
  }
}
```

## Environment variables

| Variable | Purpose | Default |
|----------|---------|---------|
| `ZREAD_TOKEN` | Zread API token, required for `zread_ask` | read from `~/.zread_token` if unset |
| `ZREAD_LANG` | Default Zread wiki language (`zh` or `en`) | `en` |
| `ZREAD_MODEL` | Default Zread answer model | auto-detected |
| `DEEPWIKI_MCP_URL` | URL of the DeepWiki MCP endpoint | `https://mcp.deepwiki.com/mcp` |
| `DEEPWIKI_API_URL` | URL of the DeepWiki reverse (Devin) API | `api.devin.ai` |
| `DEEPWIKI_TIMEOUT` | Timeout in seconds for the DeepWiki advanced backend | `120` (fast/codemap) / `300` (deep) |
| `SSL_CERT_FILE` | Custom CA bundle path if TLS verification fails | system trust store |
| `REPOWIKI_MCP_CACHE_TTL` | Seconds to cache repo metadata/outlines inside the MCP process (`0` disables) | `300` |

A tool argument (e.g. `lang`, `model`, `timeout`) takes precedence over the
corresponding environment variable.

## Tools

13 read-only tools are exposed:

| Tool | Purpose | Needs Zread token |
|------|---------|-------------------|
| `deepwiki_structure` | DeepWiki page outline for a repository | No |
| `deepwiki_contents` | Full DeepWiki contents, or a single page by title | No |
| `deepwiki_ask` | Ask DeepWiki a question (optional `fast`/`deep`/`codemap`, context, extra repos, sources, timeout) | No |
| `deepwiki_stat` | DeepWiki index metadata (commit, language, stars, topics, ...) | No |
| `codewiki_structure` | Google Code Wiki page outline | No |
| `codewiki_contents` | Full Code Wiki contents, or a single page by title | No |
| `codewiki_ask` | Ask Google Code Wiki a question | No |
| `codewiki_stat` | Code Wiki index commit metadata | No |
| `zread_structure` | Zread page outline (order, title, slug) | No |
| `zread_contents` | Read a Zread wiki page by slug, or a repository file by path/line range | No |
| `zread_ask` | Ask Zread a question | **Yes** |
| `zread_search` | Search a Zread wiki for a query | No |
| `zread_stat` | Zread repository metadata | No |

## Caching and connection reuse

The MCP server is long-lived, so it reuses work across tool calls:

- Shared `httpx` connection pools per service (Zread, the DeepWiki reverse API,
  CodeWiki) and one persistent DeepWiki MCP session, instead of a new client
  and TLS handshake per call.
- A short TTL cache (default 300 s) for repository metadata, Zread outlines,
  CodeWiki wikis, and DeepWiki index entries. Set `REPOWIKI_MCP_CACHE_TTL=0`
  to disable it, or another number of seconds to tune it.

## Compared with the CLI

The MCP server intentionally exposes only the **read-only / question-answering**
commands of `repowiki-cli`:

- Included: `structure`, `contents`, `ask`, `stat`, `search` (Zread).
- Not included: `cp`, `submit`, `refresh`, `warm`, and discovery/listing
  commands (`list`, `status`, `get`, `find`, `top`, `rand`). Use the
  `repowiki-cli` CLI directly for those.

## Development

The MCP tests live with the rest of the suite (`tests/test_mcp_*.py`):

```bash
python -m pytest tests/test_mcp_*.py -q
```
