# pingcode_mcp

基于 **Python + uv** 和官方 `mcp` SDK（`mcp>=2.0.0` / `MCPServer`）构建的 **PingCode REST API V2** MCP 服务。

- **鉴权模式**：仅支持**公有云**（`https://open.pingcode.com`）+ **企业令牌**（`OAuth2 client_credentials`，`GET /v2/auth/token?grant_type=client_credentials`），内置令牌缓存、到期前自动刷新、并发锁去重、401 自动重试及 429 限流退避。
- **业务范围**：完整封装 PingCode REST API V2「项目管理 -> 工作项 -> 管理工作项」的 **9 个核心接口**（`/v2/pjm/workitems*`）。

## 安装与环境准备

需要 Python 3.11+ 和 `uv`：

```bash
uv sync --dev
```

复制 `.env.example` 为 `.env` 并填写企业应用凭据：

```dotenv
PINGCODE_CLIENT_ID=your_client_id
PINGCODE_CLIENT_SECRET=your_client_secret
```

## 启动服务

默认使用 `stdio` 传输（可直接接入 Claude Desktop / Cursor / Antigravity 等 MCP 客户端）：

```bash
uv run pingcode-mcp
```

如需以 Streamable HTTP 方式启动（公网/非本机回环地址部署时必须设置 `PINGCODE_MCP_AUTH_TOKEN`）：

```bash
export PINGCODE_MCP_AUTH_TOKEN="your-strong-random-token"
uv run pingcode-mcp --transport streamable-http --host 0.0.0.0 --port 8000
```

> 仅监听本机回环地址（`127.0.0.1` / `localhost` / `::1`）时可不配置 `PINGCODE_MCP_AUTH_TOKEN`；若确实需要在内网无鉴权监听非回环地址，须显式传入 `--allow-unauthenticated`。

### 入站鉴权与公网安全配置（Streamable HTTP）

- `PINGCODE_MCP_AUTH_TOKEN`：调用方访问 `/mcp` 必须携带 `Authorization: Bearer <token>`；支持英文逗号分隔多个 Token，方便无停机轮换。
- `PINGCODE_MCP_ALLOWED_HOSTS`：逗号分隔的合法 `Host` 头白名单（例如 `mcp.example.com,mcp.example.com:443`），用于反向代理域名防 DNS Rebinding。
- `PINGCODE_MCP_ALLOWED_ORIGINS`：逗号分隔的合法 `Origin` 头白名单（例如 `https://mcp.example.com`）。
- `GET /health`：免鉴权健康检查端点，返回 `{"status": "ok"}`。
- 公网部署务必通过 Nginx / Caddy / Cloudflare 等反向代理终结 **HTTPS/TLS**。

### 远程 MCP 客户端配置示例（Streamable HTTP）

```json
{
  "mcpServers": {
    "pingcode": {
      "url": "https://mcp.example.com/mcp",
      "headers": {
        "Authorization": "Bearer your-strong-random-token"
      }
    }
  }
}
```

### MCP 客户端配置示例

```json
{
  "mcpServers": {
    "pingcode": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/pingcode_mcp",
        "run",
        "pingcode-mcp"
      ],
      "env": {
        "PINGCODE_CLIENT_ID": "your_client_id",
        "PINGCODE_CLIENT_SECRET": "your_client_secret"
      }
    }
  }
}
```

## Docker 部署与运行

构建镜像：

```bash
docker build -t pingcode-mcp .
```

以 Streamable HTTP 模式运行（默认监听 `0.0.0.0:8000`，请在 `.env` 中配置 `PINGCODE_MCP_AUTH_TOKEN`）：

```bash
docker run --rm -p 8000:8000 --env-file .env pingcode-mcp
```

以 `stdio` 模式运行（供本地 MCP 客户端通过标准输入输出接入）：

```bash
docker run --rm -i --env-file .env pingcode-mcp --transport stdio
```

## 已封装的 MCP Tools（共 11 个）

### 鉴权（2 个）

| Tool 名称 | 说明 |
| :--- | :--- |
| `pingcode_get_auth_status` | 查看当前企业令牌鉴权状态（脱敏，不返回密钥或明文令牌） |
| `pingcode_refresh_token` | 强制刷新企业令牌并返回脱敏后的最新状态 |

### 管理工作项（9 个）

| Tool 名称 | 对应 PingCode REST API V2 | 说明 |
| :--- | :--- | :--- |
| `pingcode_create_workitem` | `POST /v2/pjm/workitems` | 创建一个工作项 |
| `pingcode_get_workitem` | `GET /v2/pjm/workitems/{workitem_id}` | 按 `id` / `short_id` / `whole_identifier` 获取工作项详情 |
| `pingcode_bulk_get_workitems` | `POST /v2/pjm/workitems/bulk/get` | 按对象 `id` 批量获取工作项（1–100 条） |
| `pingcode_update_workitem` | `PATCH /v2/pjm/workitems/{workitem_id}` | 部分更新一个工作项 |
| `pingcode_bulk_set_workitem_property` | `POST /v2/pjm/workitems/bulk/set` | 批量为多个工作项设置同一属性值（1–100 条） |
| `pingcode_list_workitems` | `GET /v2/pjm/workitems` | 分页获取工作项列表（支持全部 25 个官方过滤/分页参数） |
| `pingcode_search_workitems` | `POST /v2/pjm/workitems/search` | 按类 MongoDB `query` 条件或已保存筛选器 `filter_id` 搜索 |
| `pingcode_archive_workitem` | `POST /v2/pjm/workitems/{workitem_id}/archive` | 归档一个工作项 |
| `pingcode_delete_workitem` | `DELETE /v2/pjm/workitems/{workitem_id}` | 删除一个工作项 |

## 测试与检查

```bash
uv run pytest -v
uv run ruff check src tests
```
