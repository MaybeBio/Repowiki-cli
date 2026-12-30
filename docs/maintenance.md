# 接口维护手册

本文件记录 `repowiki-cli` 依赖的**上游接口**：它们是什么、失效时怎么发现、怎么修。
所有外部接口本质上都可能漂移，本文把"排查 + 修复"压缩成少数几处一行改动。

> 维护原则：**接口信息尽量变成运行时数据**（自描述探测 + 回退默认值 + 一次自愈），
> 剩下的用 `scripts/smoke.py` 金丝雀脚本在漂移发生时立刻报错。

## 检测漂移：金丝雀脚本

```bash
# 快速版（fast / mcp / zread，约 20s）
python scripts/smoke.py --quick

# 全量版（含 deep / codemap，约 2-3 分钟）
python scripts/smoke.py
```

脚本对 `facebook/react` 并发跑 5 个后端，断言"有答案且字段形状对"；任一 FAIL 即退出码 `1`。
任选一个后端：`--skip fast|deep|codemap|mcp|zread`。

## 接口分层

| 层 | 后端 | 稳定度 | 维护方式 |
|----|------|--------|----------|
| 官方文档化 | DeepWiki **MCP** | 高 | 工具名从 `tools/list` 读，改名改一行 |
| 半公开·自描述 | **Zread** REST | 中 | `/chat/model` 运行时探测 + 自愈 |
| 纯逆向·无自描述 | DeepWiki **逆向**（`api.devin.ai`）、**CodeWiki** | 低 | 看门狗报警后改映射常量 |

---

## DeepWiki 逆向（`api.devin.ai`）

**相关文件**：`src/repowiki/services/deepwiki/devin.py`

| 项 | 值 / 位置 |
|----|-----------|
| 端点 | `DEFAULT_API_URL` = `https://api.devin.ai`（可 `DEEPWIKI_API_URL` 覆盖） |
| 发起问答 | `POST /ada/query`，body 里 `engine_id` |
| 取结果 | 轮询 `GET /ada/query/{query_id}`，或流式 `wss://…/ada/ws/query/{query_id}` |
| 索引管理 | `GET /ada/list_public_indexes`、`/ada/public_repo_indexing_status`、`POST /ada/warm_public_repo` |
| 引擎映射 | `ENGINE_MAP` = `{"fast": "omni", "deep": "omni", "codemap": "codemap"}` |

### 失效症状与修法

- **症状**：`deepwiki ask --mode fast/deep` 返回 `HTTP 422`，body 形如
  `Invalid engine_id 'xxx'. Must be one of: codemap, multihop, omni`（2026-12 起 `multihop_mcp` 已下线）。
- **含义**：上游把引擎 id 换名/下线了。
- **修**：按 422 里列的合法 id 更新 `devin.py` 的 `ENGINE_MAP`。
  - 注意：`multihop` 虽在枚举里，但实际返回 `400 Invalid engine_id`，是死值，别用；`fast` 与 `deep` 都用 `omni`。
- **验证**：`python scripts/smoke.py --skip mcp --skip zread --skip codemap`（跑 fast+deep）。

### 事件类型（解析时要注意）

`parse_response` 目前识别：`chunk` / `reference` / `file_contents` / `stats` / `done` /
`summary_chunk`，以及 `omni` 的 `thoughts_start`/`thoughts_end`（思考）与
`tool_call_start`/`tool_call_complete`/`tool_call_scanned_file`（工具轨迹）。
若上游新增事件导致答案变空或错乱，先在这里补分支。

### 历史变更

- 旧 `multihop_faster`（fast）、`agent`（deep）已下线 → 422。
- `omni` 是新的 deep 引擎（模型 `omni-ask-public`），会输出思考与工具调用。
- `reference.file_path` 现在带 `"Repo owner/name: "` 前缀，`_clean_reference_path` 已剥离。

---

## DeepWiki MCP

**相关文件**：`src/repowiki/services/deepwiki/client.py`

| 项 | 值 / 位置 |
|----|-----------|
| 端点 | `DEFAULT_MCP_URL` = `https://mcp.deepwiki.com/mcp`（可 `DEEPWIKI_MCP_URL` 覆盖） |
| 工具 | `tools/list` 目前列 `ask_wiki_question`、`read_wiki_contents`、`read_wiki_structure` |
| 调用 | `ask_question()` 用 `ask_wiki_question`；`read_wiki_structure()` / `read_wiki_contents()` 同名 |

### 失效症状与修法

- **症状**：`deepwiki ask`（无逆向参数，走 MCP）报 `Tool 'ask_wiki_question' failed` 或告警
  `Tool ask_question not listed by server`。
- **修**：`curl -sS https://mcp.deepwiki.com/mcp` 走一次 MCP 握手拿 `tools/list`（或直接看
  告警），把 `client.py` 里的工具名改成服务器列出的名字。
- **历史**：服务端把 `ask_question` 改名为 `ask_wiki_question`（旧名曾兼容一段时间）。

---

## Zread（`zread.ai`）

**相关文件**：`src/repowiki/services/zread/client.py`、`cli.py`

| 项 | 值 / 位置 |
|----|-----------|
| 基址 | `BASE` = `https://zread.ai` |
| 模型列表 | `GET /api/v1/chat/model`（需 Bearer token）→ 自动探测 |
| 回退模型 | `DEFAULT_MODEL` = `glm-5.3-flash` |
| 发起对话 | `POST /api/v1/talk` 建 talk，再 `POST /api/v1/talk/{id}/message`（SSE） |
| token | `ZREAD_TOKEN` 环境变量（优先），否则读 `~/.zread_token` |

### 失效症状与修法

- **症状**：`zread ask` 报 `Zread API error (code 1004): no permission`。
- **含义**：发送的模型已被下线/无权限。
- **自愈**：若模型是**自动探测**的，客户端会失效缓存 → 重拉 `/chat/model` → 重试一次。
  通常无需人工干预。
- **仍需人工修**：若自愈后仍失败（`/chat/model` 返回空或探测失败），更新
  `DEFAULT_MODEL` 回退值，或排查 `/chat/model` 是否加了新鉴权。
- **注意**：若设置了 `ZREAD_MODEL` 环境变量（或 `--model`），会被当作**显式模型**，
  被拒时**不会**自愈。若一直报 1004，先 `unset ZREAD_MODEL` 让客户端重新自动探测。
- **验证**：`python scripts/smoke.py --skip fast --skip deep --skip codemap --skip mcp`（跑 zread），或
  `curl -sS https://zread.ai/api/v1/chat/model -H "Authorization: Bearer $TOKEN"` 看当前模型。

### 历史变更

- 旧 `glm-5.1` 已下线 → 返回 `code 1004`；当前为 `glm-5.3-flash`。
- 消息端点在模型非法时返回 `content-type: application/json` 的 `{"code":1004,...}`，
  已按非 SSE 错误体处理，不再静默吞掉。

---

## CodeWiki（`codewiki.google`）

**相关文件**：`src/repowiki/services/codewiki/client.py`、`wiki.py`

| 项 | 值 / 位置 |
|----|-----------|
| 站点 | `SITE` = `https://codewiki.google` |
| 传输 | Google `batchexecute` RPC（未文档化） |

### 失效症状与修法

- **症状**：`codewiki structure/ask/stat` 报错或返回空。
- **修**：`client.py` 里的 RPC 载荷/解析 `wiki.py` 通常需要跟随 Google 前端改动调整；
  这是最不稳定的路径，优先考虑降级到 DeepWiki / Zread。

---

## 一行修复速查

| 漂移 | 改哪里 |
|------|--------|
| DeepWiki 引擎 id 换名 | `devin.py` `ENGINE_MAP` |
| DeepWiki MCP 工具改名 | `client.py` `ask_question()` 里的 `ask_wiki_question` |
| Zread 模型下线 | 通常自愈；否则 `client.py` `DEFAULT_MODEL` |
| Zread 端点变化 | `client.py` `BASE` 与各 `_request` 路径 |
| CodeWiki RPC 变化 | `codewiki/client.py` + `wiki.py` |

> 修完务必跑一次 `python scripts/smoke.py`（或 `--quick`）确认全绿。
