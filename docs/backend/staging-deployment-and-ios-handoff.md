# Paddock Sprint 002 — Staging Deployment & iOS 26 Handoff Guide (WP-6)

本指南面向运营部署与客户端研发（Agent A / Astra），记录 **Paddock Event Radar `v1.1.0-rc1` Staging 环境** 的真实部署方式、PostgreSQL 16 数据库与 Alembic 迁移校验、结构化 JSON 日志、零明文密钥治理，以及原生 iOS 26 `FlowTracerClient` / `DropEvent` 对接说明。

> **安全红线声明（Zero Secrets in Git）**：本仓库任何受控代码、容器编排文件与文档均**不包含任何真实数据库密码、JWT 或 Producer Bearer Token**。真实运行凭据仅通过仓库外的环境变量或受保护的运维凭据目录注入；数据库 `paddock.source.token_sha256` 仅存储 Producer Token 的 `SHA-256` 十六进制摘要。

---

## 1. Staging 服务地址与运行拓扑

| 组件 | 绑定地址（仅回环隔离） | 版本 / 镜像 | 职责说明 |
| :--- | :--- | :--- | :--- |
| **Paddock Staging API** | `http://127.0.0.1:8010` | `paddock-service 1.1.0rc1` (FastAPI + Uvicorn + SQLAlchemy 2.0 Async) | 提供只读活动/修订/来源查询（含 `ETag` / `304`）、iOS `DropEvent` 投影及受鉴权幂等 `Observation` 写入 |
| **PostgreSQL 16 (Staging DB)** | `127.0.0.1:55432`（容器内部 `postgres:5432`） | `pgvector/pgvector:0.8.6-pg16-bookworm` (`PostgreSQL 16.15`) | 独立 `paddock_staging` 库、`paddock` Schema、Alembic Head `0001_paddock_v1_1`、不可变证据与仅追加修订触发器 |
| **WP-3 动态浏览器开关** | `PADDOCK_BROWSER_DYNAMIC_ENABLED=false` | Fail-Closed 强校验 | 在 WP-3 R3/R4/R5 安全门禁全部通过前强制关闭，若设为 `true` 服务启动即拒绝运行 |

### 核心端点速览

- `GET http://127.0.0.1:8010/health/live` — 进程存活探针（`200 OK`）
- `GET http://127.0.0.1:8010/health/ready` — 数据库连通性（`SELECT 1` + `paddock.event`）与 Alembic Head（`0001_paddock_v1_1`）就绪探针（`200 OK` / 未就绪返回 `503`）
- `GET http://127.0.0.1:8010/v1/events` — 规范化活动分页列表（支持 `kind`, `activity_category`, `lifecycle`, `team`, `organizer`, `starts_after`, `starts_before`, `has_booking`, `updated_since` 过滤及 `ETag` / `If-None-Match` -> `304`）
- `GET http://127.0.0.1:8010/v1/events/{event_id}` — 单活动详情（含 `ETag` / `304`）
- `GET http://127.0.0.1:8010/v1/events/{event_id}/revisions` — 活动修订历史账本（`1..current_revision`）
- `GET http://127.0.0.1:8010/v1/ios/drop-events` — 100% 匹配 [`DropEvent.swift`](../../Paddock/Domain/DropEvent.swift) `Codable` 契约的 JSON 数组投影（支持 `?non_race_only=true` 与 `?activity_category=...`）
- `GET http://127.0.0.1:8010/v1/sources` — 公开来源注册表视图（绝不暴露 `token_sha256`）
- `POST http://127.0.0.1:8010/v1/observations` — FlowTracer 生产者写入接口（强制 `Authorization: Bearer <token>` + `Idempotency-Key`）

---

## 2. 部署指南（Docker Compose 与本地守护模式）

仓库提供完整的容器化基础设施文件：
- [`infra/.env.staging.example`](../../infra/.env.staging.example)：零密钥环境变量模板
- [`infra/Dockerfile.paddock-api`](../../infra/Dockerfile.paddock-api)：非 Root（`UID 10001`）精简镜像，内置 `/health/ready` `HEALTHCHECK`
- [`infra/compose.staging.yaml`](../../infra/compose.staging.yaml)：PostgreSQL 16 + `paddock-api` 编排（只读根文件系统 `read_only: true`、`cap_drop: [ALL]`、`no-new-privileges:true`、严格绑定 `127.0.0.1`）
- [`backend/scripts/run_staging.py`](../../backend/scripts/run_staging.py)：启动前密钥强度校验、WP-3 Fail-Closed 校验、自动执行 `alembic upgrade head`、数据库就绪自检与 `structlog` JSON 日志服务入口

### 方式 A：Docker Compose 一键部署（推荐用于 Linux VPS / 独立服务器）

1. 在**仓库目录之外**（或已被 `.gitignore` 严格拦截的受控凭据路径）基于 [`infra/.env.staging.example`](../../infra/.env.staging.example) 生成真实环境变量文件（切勿入库）：
   ```bash
   cp infra/.env.staging.example /etc/paddock/.env.staging
   chmod 600 /etc/paddock/.env.staging
   # 使用 CSPRNG 生成 >=32 字符随机密码填入 POSTGRES_PASSWORD 与 PADDOCK_DATABASE_URL
   ```
2. 启动 PostgreSQL 16 与 Staging API：
   ```bash
   docker compose --env-file /etc/paddock/.env.staging -f infra/compose.staging.yaml up -d --build
   ```

### 方式 B：本机回环 PostgreSQL 16 + `run_staging.py` 守护进程

当本机回环已运行 `paddock-pg16`（`127.0.0.1:55432/paddock_staging`）时，通过 [`backend/scripts/run_staging.py`](../../backend/scripts/run_staging.py) 启动：

```powershell
# 1. 仅执行启动前安全审计 + Alembic 迁移至 head + PostgreSQL 就绪校验
python backend/scripts/run_staging.py --env-file <OUT_OF_BAND_ENV_FILE> --check-only

# 2. 启动 Staging API（默认监听 127.0.0.1:8010）
python backend/scripts/run_staging.py --env-file <OUT_OF_BAND_ENV_FILE> --host 127.0.0.1 --port 8010
```

> **开发沙箱网络提示**：若本机终端设置了全局 `HTTP_PROXY`，访问本地回环 `127.0.0.1:8010` 时请设置 `$env:NO_PROXY = "127.0.0.1,localhost"`（或在 Python `httpx.Client` 中传入 `trust_env=False`）。

---

## 3. 健康探针与结构化 JSON 日志实测样例

### 3.1 `/health/live` 与 `/health/ready` 实测响应

```http
GET /health/live HTTP/1.1
Host: 127.0.0.1:8010

HTTP/1.1 200 OK
content-type: application/json
x-api-version: 1.1.0-rc1

{"status":"ok","service":"paddock-event-radar","version":"1.1.0-rc1"}
```

```http
GET /health/ready HTTP/1.1
Host: 127.0.0.1:8010

HTTP/1.1 200 OK
content-type: application/json
x-api-version: 1.1.0-rc1

{"status":"ready","service":"paddock-event-radar","version":"1.1.0-rc1","database":"ok","migration_head":"0001_paddock_v1_1"}
```

### 3.2 `structlog` 结构化 JSON 日志实测输出（零敏感头 / 零密钥泄露）

```json
{"environment": "staging", "version": "1.1.0-rc1", "db_host": "127.0.0.1", "db_port": 55432, "db_name": "paddock_staging", "db_user": "paddock", "browser_dynamic_enabled": false, "event": "staging_preflight_validated", "level": "info", "timestamp": "2026-12-01T12:53:48.386289Z"}
{"target_revision": "head", "event": "staging_migrations_applied", "level": "info", "timestamp": "2026-12-01T12:53:48.730246Z"}
{"database": "ok", "migration_head": "0001_paddock_v1_1", "bind_host": "127.0.0.1", "bind_port": 8010, "event": "staging_database_ready", "level": "info", "timestamp": "2026-12-01T12:53:48.812109Z"}
{"service": "paddock-event-radar", "version": "1.1.0-rc1", "environment": "staging", "event": "paddock_service_started", "level": "info", "timestamp": "2026-12-01T12:53:49.128053Z"}
{"method": "GET", "path": "/health/live", "status_code": 200, "duration_ms": 23.96, "event": "http_request", "level": "info", "timestamp": "2026-12-01T12:54:52.350279Z"}
```

---

## 4. 带外（Out-of-Band）Producer Token 签发与 FlowTracer 真实非正赛活动入库

### 4.1 签发源级 Bearer Token（`mint_producer_token.py`）

[`backend/scripts/mint_producer_token.py`](../../backend/scripts/mint_producer_token.py) 负责在 `paddock.source` 表中注册来源并生成高熵随机令牌（`pdk_live_<source>_<csprng>`）：
- 数据库中仅写入 `SHA-256(token)`（`token_sha256` 字段）；
- 脚本内置工作区路径防呆检查（`_assert_outside_git_worktree`）：若 `--output-credentials` 或 `--output-tokens-map` 指向 Git 仓库目录内部，脚本将直接抛出异常拒绝写入，杜绝凭据误提交。

```powershell
python backend/scripts/mint_producer_token.py `
  --env-file <OUT_OF_BAND_ENV_FILE> `
  --registry docs/backend/sources/non-race-source-registry.json `
  --rotate `
  --output-credentials <OUT_OF_BAND_DIR>/staging_producer_credentials.json `
  --output-tokens-map <OUT_OF_BAND_DIR>/staging_producer_tokens.json
```

Staging 实测注册结果（11 个非正赛来源全部写入 `paddock.source`，其中 6 个已完成实时合规静态抓取的来源启用并签发 SHA-256 哈希令牌，5 个受上游 WAF/路径限制的待命来源保持 `enabled = false`）：
- 已启用（`enabled = true`）：`williams-racing-fanzone` (Tier 4), `mclaren-fan-events` (Tier 4), `silverstone-museum-events` (Tier 3), `mercedes-official-store` (Tier 4), `mercedes-team-events` (Tier 4), `yas-marina-fan-events` (Tier 3)
- 待命禁用（`enabled = false`）：`f1-exhibition-official`, `ferrari-museums-events`, `f1-arcade-events`, `puma-f1-activations`, `lego-f1-partnership`

### 4.2 将真实 FlowTracer 非正赛活动写入 Staging API（`ingest_to_paddock.py`）

```powershell
$env:NO_PROXY = "127.0.0.1,localhost"
python -m acquirers.ingest_to_paddock `
  --api-url "http://127.0.0.1:8010" `
  --tokens-json <OUT_OF_BAND_DIR>/staging_producer_tokens.json `
  --verify-ios
```

实测通过真实 `POST http://127.0.0.1:8010/v1/observations` 提交 **8 条真实 F1 非正赛观测记录**（全部返回 `202 Accepted` + `GET /v1/observations/{id}` 回执校验通过），经 WP-4 四阶段实体消解归并为 **7 个规范化非正赛活动**（其中 `mercedes-official-store` 与 `mercedes-team-events` 关于 2026 车队总冠军纪念服饰发售的两条独立来源观测被自动合并至同一规范化 `Event` 实体并保留双源 `sources` 归因），每条活动完整保留 WP-5 要求的全部 9 项核心字段：
1. 活动名称（`title`）
2. 活动类别（`kind` + `activity_category`）
3. 开始与结束日期（`start_date` / `end_date`）
4. 地区及场馆（`location`）
5. 主办方（`organizer`）
6. 原始来源（`sources[].source_id` + `source_url` + `observed_at`）
7. 最后核验时间（`last_verified_at`）
8. 活动状态（`lifecycle`）
9. 预约入口（`booking_channel` / `booking_url`）

---

## 5. 原生 iOS 26 客户端（Agent A / Astra）无缝对接指南

我们在**零修改 `Paddock/*.swift`** 的前提下，同时支持 Astra 客户端的两种读取路径：

### 路径 1：直接复用现有 [`HTTPFlowTracerClient.swift`](../../Paddock/Domain/HTTPFlowTracerClient.swift)（生产 / HTTPS 网关模式）

Astra 已实现的 `HTTPFlowTracerClient` 请求 `GET /v1/events?limit=100` 与 `GET /v1/events/{event_id}`，校验 `ETag` / `If-None-Match`（`304 Not Modified`）与 `next_cursor` 游标分页，并将 `WireEvent` 转换为 `DropEvent`（`revision >= 1`，因此 `event.isSample == false`）。

- **注意**：`RadarEndpoint` 通过 `DropEvent.webURL(_:)` 强制要求 `https://` 协议头（符合 iOS ATS 安全基线）。在远端 Staging 域名（如 Caddy / Cloudflare Tunnel / Nginx TLS 反代至 `127.0.0.1:8010`）下，只需传入 HTTPS 根地址即可零改动运行：
  ```swift
  let endpoint = try RadarEndpoint("https://staging-radar.example.com")
  let client = HTTPFlowTracerClient(endpoint: endpoint)
  await store.refresh(in: modelContext, from: client)
  ```

### 路径 2：本机 Xcode iOS Simulator 直连 `http://127.0.0.1:8010/v1/ios/drop-events`（零配置本地联调实现）

在 macOS 本机运行 Xcode iOS 26 Simulator 联调回环 `http://127.0.0.1:8010`（无本地 TLS 证书）时，`GET /v1/ios/drop-events` 直接输出与 [`DropEvent.swift`](../../Paddock/Domain/DropEvent.swift) 存储属性 **100% 逐字段对齐** 的 JSON 数组：
- 所有时间戳（`bookingStartTime`, `announcedAt`, `startsAt`, `endsAt`, `attributions[].observedAt`）统一格式化为整秒 UTC `YYYY-MM-DDTHH:MM:SSZ`，可直接由 Swift 标准库 `JSONDecoder` 的 `.iso8601` 策略解码；
- `team` 安全收敛于 `{mercedes, ferrari, mclaren, redbull}`，`category` 安全收敛于 `{popup, merchDrop, watchParty}`，同时附带 `revision`、`publishedLifecycle`、`startDate`、`endDate` 与 `attributions`（使 `DropEvent.isSample` 自动为 `false`，真实 `bookingURL` 自动激活）。

Agent A 可在本地 Simulator 调试时直接使用以下 `FlowTracerClient` 实现：

```swift
import Foundation

struct StagingDropEventClient: FlowTracerClient {
    var baseURL: URL = URL(string: "http://127.0.0.1:8010")!
    var nonRaceOnly: Bool = true
    var session: URLSession = .shared

    func events() async throws -> [DropEvent] {
        var components = URLComponents(
            url: baseURL.appendingPathComponent("v1/ios/drop-events"),
            resolvingAgainstBaseURL: false
        )!
        if nonRaceOnly {
            components.queryItems = [URLQueryItem(name: "non_race_only", value: "true")]
        }
        var request = URLRequest(url: components.url!)
        request.setValue("application/json", forHTTPHeaderField: "Accept")

        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200 else {
            throw URLError(.badServerResponse)
        }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode([DropEvent].self, from: data)
    }
}
```

---

## 6. Staging 端到端自动化验收（`test_ios_staging_e2e.py`）

[`backend/tests/test_ios_staging_e2e.py`](../../backend/tests/test_ios_staging_e2e.py) 对运行中的 `http://127.0.0.1:8010` 执行以下 4 项真实 HTTP E2E 断言：
1. `test_staging_liveness_and_readiness`：验证 `/health/live` (`200`)、`/health/ready` (`200`, `database="ok"`, `migration_head="0001_paddock_v1_1"`) 与 `X-API-Version: 1.1.0-rc1`。
2. `test_staging_sources_provisioned_without_secret_leakage`：验证已启用来源正常公开，且响应体绝不包含 `token_sha256` 或明文令牌。
3. `test_staging_v1_events_real_non_race_wp5_fields_and_etag`：验证 `/v1/events` 返回真实非正赛活动、全部 9 项 WP-5 字段齐备、`/v1/events/{id}` 与 `/revisions` 一致，且 `If-None-Match` 返回 `304 Not Modified`。
4. `test_staging_ios_drop_events_matches_drop_event_swift_codable`：直接读取仓库内 `Paddock/Domain/DropEvent.swift` 提取结构体存储属性，逐项验证 `/v1/ios/drop-events?non_race_only=true` 返回的 UUID、枚举值、6 位十六进制色值、IANA 时区以及整秒 UTC ISO-8601 时间戳（100% 兼容 Swift `JSONDecoder` `.iso8601`）。

执行命令：

```powershell
Set-Location backend
pytest tests/test_ios_staging_e2e.py -o addopts=""
```
