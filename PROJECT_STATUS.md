# Paddock · Sprint 001 & Sprint 002

**2026-12-07 · Sprint 002 九项验收条件与 Sprint 001 七项验收条件已全部满足并经独立核验。**
- **前端（Agent A · Astra 6.2）**：iOS 26 原生原型（`codex/sprint-001` @ `b4dd796`、`codex/sprint-002-ios` @ `ab1272d`）在 Xcode 26.5 的 iPhone 17 Pro 模拟器上编译、启动并通过 `5/5` XCTest UI 测试；原生客户端保持零修改，仍使用明确标注的四条本机 Mock 样例，并已准备好对接 Staging `GET /v1/ios/drop-events`。
- **后端与情报基础设施（Agent B · Antigravity Swarm）**：在隔离工作树 `D:\Paddock\.worktrees\sprint-002-backend`（分支 `feat/sprint-002-backend`）与 FlowTracer 隔离工作树 `D:\FlowTracer-wt\paddock-sprint-001`（分支 `feat/paddock-event-radar-v1` @ `7e6acf6c41312d431182e3ec1fe75986acf6a648`，直接基于 `origin/main@81b470f5`）上，已落地真实的 **FastAPI `v1.1.0-rc1` 服务 + PostgreSQL 16.15（Alembic `0001_paddock_v1_1`）+ 4 阶段实体消歧与版本修订引擎 + FlowTracer Scrapling `0.4.15` F1 非比赛日真实采集管道 + 本地环回 Staging 服务（`http://127.0.0.1:8010`）**。
- **诚实边界披露**：当前 Staging 环境仅在本地环回 `127.0.0.1:8010` 运行（非公网生产部署），WP-3 动态浏览器保持 fail-closed 禁用（`BROWSER_DYNAMIC_ENABLED=False`，`R3=FAIL`、`R4/R5=BLOCKED`），`main` 分支尚未合并（仅通过 PR 审阅）。

---

## Sprint 002 九项验收核对（WP-1 ~ WP-6）

| # | 验收条件 | 结果与核验证据 |
| --- | --- | --- |
| 1 | OpenAPI `1.1.0-rc1` 与架构决策对齐 | `contracts/openapi-paddock-v1.1.yaml`（OpenAPI `3.1.0`，`version: 1.1.0-rc1`）覆盖全部 9 个端点、73/73 `$ref` 解析通过，100% 保持 v1.0 线级兼容，并新增 `/health/live`、`/health/ready`、`/v1/events/{event_id}/revisions`、`/v1/sources`、`/v1/ios/drop-events` 及 WP-5 字段（`activity_category`、`organizer`、`booking_url`、`last_verified_at`）。`ADR-005` 已追加至架构决策文档；FlowTracer 纯标准库领域模块（`paddock_event_radar.py` 599 行、`test_paddock_event_radar.py` 515 行）在 `feat/paddock-event-radar-v1@7e6acf6` 通过 `pytest`（`9 passed in 0.09s`）、`ruff`、`mypy --strict` 与 `architecture_gate`（`passed, p0_total=0, introduced=0`）。 [OpenAPI v1.1](contracts/openapi-paddock-v1.1.yaml) · [ADR 001–005](docs/backend/architecture-decisions-and-resolution.md) · [FlowTracer PR 摘要](docs/backend/flowtracer-pr-paddock-radar.md) |
| 2 | 真实 PostgreSQL 16 与全周期迁移 | Docker `paddock-pg16`（PostgreSQL 16.15，仅绑定 `127.0.0.1:55432`）运行 `paddock_test` 与 `paddock_staging`。SQLAlchemy 2.0 异步模型与 Alembic 迁移 `0001_paddock_v1_1` 实测通过 `upgrade head -> downgrade base -> upgrade head`，验证 `DEFERRABLE INITIALLY DEFERRED` 外键、`observation` 不可变触发器（SQLSTATE `55000`）与 `event_revision` 追加写触发器（SQLSTATE `55000`）。 [Alembic 迁移](backend/alembic/versions/0001_paddock_v1_1.py) · [ORM 模型](backend/paddock_service/models.py) · [迁移测试](backend/tests/test_migrations.py) |
| 3 | 真实 API 读写与 ETag 分页 | FastAPI 服务实现 `GET /v1/events`（不可变 UUID 游标分页、多维筛选、`ETag`/`304`、`X-API-Version: 1.1.0-rc1`）、`GET /v1/events/{event_id}`、`GET /v1/events/{event_id}/revisions`、`GET /v1/sources`、`POST /v1/observations`、`GET /v1/observations/{observation_id}` 与 `/health/{live,ready}`。 [API 路由](backend/paddock_service/api.py) · [契约测试](backend/tests/test_api_contracts.py) |
| 4 | 幂等性与来源令牌权限隔离 | `POST /v1/observations` 强制 `Bearer` SHA-256 令牌校验（`401`/`403`）、`allowed_hosts` 域名校验（`422`）及 `Idempotency-Key` 原子幂等（原样重放返回 `202` 原 `observation_id`，同键异体返回 `409`）；`GET /v1/observations/{id}` 对跨来源访问返回 `404` 严格隔离。 [鉴权模块](backend/paddock_service/auth.py) · [幂等与鉴权测试](backend/tests/test_idempotency_and_auth.py) |
| 5 | 实体消歧、版本修订与失败非取消 | `paddock_service/intelligence.py` 在 `pg_advisory_xact_lock` + 行锁事务内执行 4 阶段确定性消歧与 5 级权威裁决：同活动跨来源合并（Mercedes WCC Drop 双源合并）、同日异地活动分离（London vs Madrid / Birmingham）、事实变更自动递增 `revision + 1`；`record_source_fetch_failure` 证明上游抓取失败（403/404/TLS 错误）绝不取消已发布活动。 [情报消歧引擎](backend/paddock_service/intelligence.py) · [消歧与修订测试](backend/tests/test_intelligence_and_revisions.py) |
| 6 | FlowTracer 真实 F1 非比赛日采集入库 | 建立覆盖 WP-5 7 类非比赛日活动的 11 来源注册表（`browser_dynamic_enabled: false`），遵守 `robots.txt` 与零绕过原则，通过 Scrapling `0.4.15` 完成 8 次真实 HTTP 200 采集与 3 次诚实负向留证（403/404），经 `ingest_to_paddock.py` 通过 `POST /v1/observations` 真实写入 `paddock_staging`（`8/8 applied -> 7` 规范活动，全部保留 9 项 WP-5 字段）。 [非比赛日来源注册表](docs/backend/sources/non-race-source-registry.json) · [Sprint 002 采集留证](docs/backend/sources/sprint-002-non-race-captures.json) · [非比赛日采集报告](docs/backend/sources/non-race-acquisition-report.md) · [入库客户端](backend/acquirers/ingest_to_paddock.py) · [采集测试](backend/tests/test_non_race_acquirers.py) |
| 7 | Staging 环境与 iOS `DropEvent` 可读性 | 本地 Staging API（`http://127.0.0.1:8010`）连通真实 PG 16 运行，`/health/live` 与 `/health/ready` 返回 `200`（`database: ok, migration_head: 0001_paddock_v1_1`）；`GET /v1/ios/drop-events?non_race_only=true` 返回 7 条与 `Paddock/Domain/DropEvent.swift` `Codable` + 整秒 UTC `.iso8601` 完全兼容的 JSON 记录，并提供 `HTTPFlowTracerClient` 接入指南。 [Staging 部署与 iOS 交接](docs/backend/staging-deployment-and-ios-handoff.md) · [E2E 测试](backend/tests/test_ios_staging_e2e.py) · [Compose 配置](infra/compose.staging.yaml) |
| 8 | 全量自动化测试与静态门禁 | `backend/` 独立核验：`ruff check .`（`All checks passed!`）、`mypy --strict paddock_service acquirers scripts tests`（`0` 问题 / 24 源文件）、`pytest` 全套 6 个测试文件 **`20 passed in 9.71s`**（真实 PostgreSQL 16 + 真实 Staging HTTP 服务）。 [Staging 运行脚本](backend/scripts/run_staging.py) |
| 9 | 零密钥入库与前端零触碰 | `.gitignore` 严格拦截 `.env*`、凭据与令牌文件，仅保留模板 `infra/.env.staging.example`；`mint_producer_token.py` 强制禁止将明文凭据写入 Git 工作树；`git diff --name-only Paddock` 为空，零修改 `Paddock/*.swift`、`Paddock.xcodeproj` 或 `docs/frontend/*`。 [令牌签发脚本](backend/scripts/mint_producer_token.py) · [环境示例](infra/.env.staging.example) |

---

## Sprint 001 七项验收基准（已保留）

| # | 验收条件 | 结果与核验证据 |
| --- | --- | --- |
| 1 | 双方检查共享工作区 | 前后端检查 `D:\Paddock` 与 `D:\FlowTracer` 状态；前端位于 `codex/sprint-001`（`b4dd796`、`f9f94d2`），Sprint 001 后端扩展隔离于 `D:\Paddock-wt\antigravity-sprint-001`（`antigravity/sprint-001-backend`）。 |
| 2 | 前后端边界与架构决策 | 原生客户端经只读 `FlowTracerClient` 拉取已发布活动，授权生产者提交不可变 `Observation`。 [契约边界](contracts/README.md) · [架构决策 ADR 001–005](docs/backend/architecture-decisions-and-resolution.md) |
| 3 | 初版原生设计系统 | iOS 26 四栏导航、`.glassEffect()`、`MeshGradient`、缩放转场、全息海报卡与模拟器 `5/5` XCTest。 [设计系统规范](docs/frontend/DESIGN_SYSTEM.md) · [iOS 测试报告](docs/frontend/TEST_REPORT.md) · [GitHub 工作流记录](https://github.com/lucaschang2021/Paddock/actions/runs/46588536208) |
| 4 | 双方确认事件契约 | OpenAPI v1.0 / v1.1 与 PostgreSQL 16 DDL 及约束检查脚本验证通过。 [OpenAPI v1.0](contracts/openapi.yaml) · [SQL v1.0](contracts/paddock.sql) · [SQL v1.1](contracts/paddock-schema-v1.1.sql) · [SQL v1.1 约束测试](contracts/check_paddock_v1_1.sql) |
| 5 | 核实动态采集状态与部署方案 | `BROWSER_DYNAMIC_ENABLED=False`，WP-3 `R3=FAIL`、`R4/R5=BLOCKED`，评估 4 类部署方案并推荐 2-vCPU/4-GiB Linux VPS 试点。 [Antigravity FlowTracer 审计](docs/backend/antigravity-flowtracer-audit.md) · [WP-3 重启与风险评估](docs/backend/antigravity-wp3-reactivation-and-risks.md) · [基线审计](docs/backend/flowtracer-audit.md) · [基线计划](docs/backend/wp3-plan-and-risks.md) |
| 6 | 首次及多源真实 F1 采集留证 | 12 来源注册表 + 6 项真实 HTTPS 采集经 Scrapling `0.4.15` 解析与离线 SHA-256 校验（`verify_flowtracer_f1_acquisitions.py`、`verify_capture.py` 退出码 `0`）。 [来源注册表](docs/backend/sources/source-registry.json) · [多源留证](docs/backend/sources/antigravity-f1-captures.json) · [离线核验器](docs/backend/sources/verify_flowtracer_f1_acquisitions.py) · [采集报告](docs/backend/sources/antigravity-acquisition-report.md) · [FIA 阿布扎比留证](docs/backend/sources/fia-2026-abu-dhabi.json) · [FIA 核验脚本](docs/backend/sources/verify_capture.py) |
| 7 | 交付文件与分支无冲突 | Git 索引无未合并条目，零冲突标记；保留本地未跟踪预览文件 `Paddock-Windows.html` 与 `Simulator/`。 |

---

## 运行边界、非生产状态与剩余依赖披露

- **客户端真机验证边界**：iOS 原型提交 `b4dd796`（及 `codex/sprint-002-ios` @ `ab1272d`）已完成模拟器 UI 测试，仍默认使用明确标注的四条本机 Mock 样例；物理陀螺仪传感器手感、VoiceOver、大字号、旧版 SwiftData 迁移、EventKit 日历写入及真机连接 Staging API 仍需实体 iPhone 验证。 [iOS 测试报告](docs/frontend/TEST_REPORT.md) · [iOS 对接指南](docs/backend/staging-deployment-and-ios-handoff.md)
- **后端本地 Staging 非公网生产状态**：Sprint 002 后端服务已在本地 Docker PostgreSQL 16 + `http://127.0.0.1:8010` 真实跑通读写、消歧、鉴权与采集入库，但尚未部署至公网 TLS 反向代理、多副本生产集群与定时后台调度器（`cron` / worker queue）。
- **WP-3 动态浏览器阻塞状态**：FlowTracer 产品动态浏览器采集继续保持 fail-closed 禁用（`BROWSER_DYNAMIC_ENABLED=False`），`paddock_service/config.py` 启动校验强制禁止开启动态浏览器；在完成 `R3 -> R4 -> R5 -> Admission` 门禁前严禁开启。Sprint 001 与 Sprint 002 全部真实 F1 采集均通过合规静态 HTTPS 完成。 [WP-3 重启计划与风险](docs/backend/antigravity-wp3-reactivation-and-risks.md)

---

**执行归属说明**：前端原生客户端与交互测试由 **Astra 6.2** 执行；后端与情报基础设施（Sprint 001 审计/契约/首轮采集与 Sprint 002 PostgreSQL 16、FastAPI 服务、实体消歧、非比赛日真实采集、本地 Staging E2E、独立核验及 PR 收口）由 **Antigravity Swarm** 在严格遵循 FlowTracer 架构治理门禁下执行并独立核验。
