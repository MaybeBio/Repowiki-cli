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
| `HTTPS_PROXY` / `HTTP_PROXY` | Optional proxy for all upstream requests (HTTP and WebSocket; `NO_PROXY` honored by httpx) | unset |
| `REPOWIKI_MCP_CACHE_TTL` | Seconds to cache repo metadata/outlines inside the MCP process (`0` disables) | `300` |
| `REPOWIKI_MCP_CODEWIKI_TIMEOUT` | Per-request timeout in seconds for CodeWiki tool calls | `45` |
| `GITHUB_TOKEN` / `GH_TOKEN` | Optional token for `stale=true` GitHub HEAD lookups (raises the API rate limit) | unset |

A tool argument (e.g. `lang`, `model`, `timeout`) takes precedence over the
corresponding environment variable.

## Tools

25 tools are exposed (all `repowiki-cli` service commands):

| Tool | Purpose | Needs Zread token |
|------|---------|-------------------|
| `deepwiki_structure` | DeepWiki page outline for a repository | No |
| `deepwiki_contents` | Full DeepWiki contents, or a single page by title (accepts numbered titles from `deepwiki_structure`; optional `max_chars`) | No |
| `deepwiki_ask` | Ask DeepWiki a question (optional `fast`/`deep`/`codemap`, context, extra repos, sources, timeout, `query_id` continuation, reasoning/tool trace, `no_summary`, `mermaid`, `include_query_id`) | No |
| `deepwiki_stat` | DeepWiki index metadata (commit, language, stars, topics, ...); `stale=true` compares against GitHub HEAD | No |
| `deepwiki_list` | Search DeepWiki's indexed public repositories | No |
| `deepwiki_status` | Check a repository's indexing status on DeepWiki | No |
| `deepwiki_get` | Retrieve a previous DeepWiki answer by `query_id` (optional `mermaid`) | No |
| `deepwiki_warm` | Pre-warm a repository's documentation cache (changes upstream state) | No |
| `deepwiki_cp` | Export the whole wiki as Markdown files plus `llms.txt` | No |
| `codewiki_structure` | Google Code Wiki page outline | No |
| `codewiki_contents` | Full Code Wiki contents, or a single page by title (optional `max_chars`) | No |
| `codewiki_ask` | Ask Google Code Wiki a question | No |
| `codewiki_stat` | Code Wiki index commit metadata; `stale=true` compares against GitHub HEAD | No |
| `codewiki_cp` | Export the whole wiki as Markdown files plus `llms.txt` | No |
| `zread_structure` | Zread page outline (order, title, slug) | No |
| `zread_contents` | Read a Zread wiki page by slug, or a repository file by path/line range (optional `max_chars`) | No |
| `zread_ask` | Ask Zread a question; pass back its `talk_id`/`parent_message_id` to continue a thread | **Yes** |
| `zread_search` | Search a Zread wiki for a query | No |
| `zread_stat` | Zread repository metadata; `stale=true` compares against GitHub HEAD | No |
| `zread_find` | Search Zread for repositories (optional `limit`) | No |
| `zread_top` | Zread trending repositories (optional `weeks`) | No |
| `zread_rand` | Random Zread repository recommendation (optional `topic`) | No |
| `zread_cp` | Export the whole wiki as Markdown files plus `llms.txt` | No |
| `zread_refresh` | Request a re-index of a repository (changes upstream state) | No |
| `zread_submit` | Submit a repository for indexing (changes upstream state) | **Yes** |

## Caching and connection reuse

The MCP server is long-lived, so it reuses work across tool calls:

- Shared `httpx` connection pools per service (Zread, the DeepWiki reverse API,
  CodeWiki), instead of a new client and TLS handshake per call. The official
  DeepWiki MCP backend opens one session per call (its session is bound to the
  task that opened it).
- A short TTL cache (default 300 s) for repository metadata, Zread outlines,
  CodeWiki wikis, and DeepWiki index entries. Set `REPOWIKI_MCP_CACHE_TTL=0`
  to disable it, or another number of seconds to tune it.
- `deepwiki_ask` appends the `query_id` (when known) so the answer can be
  fetched later with `deepwiki_get` or continued via `query_id`; pass
  `include_query_id=false` to omit it.
- `zread_ask` appends `talk_id` and `parent_message_id` (unless
  `include_thread=false`); pass both back to `zread_ask` for a follow-up in the
  same talk. Omitting `talk_id` starts a new thread.

## Compared with the CLI

All service commands are exposed as tools. The only CLI options not represented
are presentation/interactive ones (`--json`, `--rich`, `--save`, `--stream`,
`--human`, and the interactive REPL).

Notes on side-effecting tools:

- `*_cp` tools write files to the MCP server's filesystem. Pass an explicit
  `output_dir` when you care where files land (absolute, or relative to the
  server's working directory); when omitted the directory defaults to
  `owner_repo`.
- `zread_refresh`, `zread_submit`, and `deepwiki_warm` change upstream state
  (re-indexing, indexing queue, cache warm). `zread_submit` requires a Zread
  token.

## Development

The MCP tests live with the rest of the suite (`tests/test_mcp_*.py`):

```bash
python -m pytest tests/test_mcp_*.py -q
```
