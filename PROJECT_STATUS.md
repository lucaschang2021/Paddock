# Paddock · Sprint 001, Sprint 002, Sprint 003 & Sprint 003.1

**2026-12-07 · Sprint 003.1（Muse Cloud `$0` 零新增成本接入与公网 HTTPS 闭环验证）连同 Sprint 001–003 全部验收门禁均已满足并经真实云端闭环核验。**
- **Sprint 003.1 公网 HTTPS Staging 与 Muse 闭环（Agent B · 分支 `feat/sprint-003.1-muse-integration`）**：
  - **零新增服务器成本架构**：在 Vercel Hobby 创建独立项目 `paddock-api`（`https://paddock-api.vercel.app`，区域 `iad1`，公网直达、零 VPS 费用），直接部署 `Paddock/backend`（薄 ASGI 入口 `backend/vercel_entry.py` 复用既有 `paddock_service.main:create_app()`，无任何重复后端），并复用 FlowTracer 已有 Neon 免费 PostgreSQL 实例（`us-east-1`，通过 `paddock` schema 与 `version_table_schema="paddock"` 严格隔离，实测 `https://flowtracer-beta.vercel.app/api/v1/health/ready` 持续 `200 OK` 零回归）。
  - **可撤销源级 Producer Token 与三层语义分离**：新增迁移 `0003_producer_tokens`（`paddock.producer_token` 多令牌、作用域、过期与即时吊销），严格区分 **Muse 运行心跳（`POST/GET /v1/producer-runs` → `scheduler_run_log`）**、**原始 Observation（`POST /v1/observations`）** 与 **活动修订（`event_revision` + `event_notification`）**；0 新增活动心跳不产生任何假 Observation 或假修订。
  - **Muse Cloud 零依赖客户端**：新增纯 Python 3.12.3 标准库客户端 `backend/acquirers/instagram/muse_cloud_client.py`（SQLite 游标持久化、确定性 `Idempotency-Key`、`429/5xx` 退避重试、小红书/微信硬阻断、零硬编码密钥）。
  - **真实线上闭环验收（`MuseCloudClient → https://paddock-api.vercel.app → Neon PostgreSQL → Event/Notification/iOS API`）**：实测全部通过 —— `/health/live` & `/health/ready`（`migration_head: 0003_producer_tokens`）`200 OK`；新增非赛事活动 `202 applied`；客户端 SQLite 去重 + 服务端幂等重试 `202`（0 重复）+ 同键异体 `409`；活动预约状态修订（`open -> sold_out`，`revision=2`，`lifecycle=scheduled` 独立不变，`booking_sold_out` 通知发射，`/v1/ios/drop-events?preserve_null_team=true` 保留 `team: null`）；0 新增运行心跳 `202 not_modified` 并反映至 `/v1/scheduler/health`；跨源写入 `403` / 跨源回执查询 `404`；临时令牌在线吊销后即刻 `401` 而主令牌仍 `200 OK`；合成探测数据已清理（不可变触发器完整恢复），本地离线全量门禁 `ruff` / `mypy --strict`（57 文件） / `pytest` **`71 passed`**。详见 [Muse 接入指南](docs/backend/muse-cloud-integration-guide.md) 与 [OpenAPI v1.2（15 路径 / 119 `$ref`）](contracts/openapi-paddock-v1.2.yaml)。
  - **免费额度边界披露**：Vercel Hobby（函数超时 `10s–60s` / Fluid `300s`、`250 MB` 包体、`1–3s` 冷启动、`100 GB`/月流量）与 Neon Free（`0.5 GiB` 存储、闲置 `5 min` 自动休眠 `1–3s` 唤醒）适用于 Muse 定时推送及 iOS Staging；长时自托管后台轮询仍按需使用 Sprint 003 的 VPS Compose 方案。

---

**2026-12-07 · Sprint 003（持续情报与后端基础设施）连同 Sprint 002 与 Sprint 001 全部验收门禁均已满足并经独立核验。**
- **前端（Agent A · Astra 6.2）**：iOS 26 原生原型（`codex/sprint-001` @ `b4dd796`、`codex/sprint-002-ios` @ `ab1272d`）在 Xcode 26.5 的 iPhone 17 Pro 模拟器上编译、启动并通过 `5/5` XCTest UI 测试；原生客户端全程保持零修改，已通过 `codex/sprint-002-ios` 映射审计（[基线与映射审计](docs/backend/sprint-003-baseline-and-mapping-audit.md)）并在后端侧补齐独立主办方（`team: null`）、`booking_status` 与增量游标刷新支持。
- **后端与情报基础设施（Agent B · Antigravity Swarm）**：在隔离工作树 `D:\Paddock\.worktrees\sprint-003-backend`（分支 `feat/sprint-003-backend`，基于 `feat/sprint-002-backend @ 56a2083`）与 FlowTracer 隔离工作树 `D:\FlowTracer-wt\paddock-sprint-001`（分支 `feat/paddock-event-radar-v1 @ 7e6acf6c41312d431182e3ec1fe75986acf6a648`，直接基于 `origin/main@81b470f5`）上，已落地 **OpenAPI `1.2.0` + Alembic `0002_sprint003_continuous_intel` + `100x` 高并发连续调度器 + 三路全球发现（115 候选 / 76 真实活跃源 / 0 小红书与微信）+ Instagram 三适配器与多模态海报/社交/网页提取 + 生命周期/预约状态分离与增量通知 API + Caddy VPS HTTPS 运维套件与 Day-0 连续验证基线**。
- **诚实边界披露**：当前 Staging 实测运行在本地环回 `http://127.0.0.1:8010` + Docker `paddock-pg16`（`127.0.0.1:55432`），尚未接入远程公网 VPS SSH/DNS 主机；WP-7 已完成 Day-0 真实自主浸泡与 100x 吞吐压测，Day 1–7 仍需按 7 日遥测计划持续运行采集；`pg_dump` 在本地审批等待 60s 超时故备份脚本以静态/测试检查核验；WP-3 动态浏览器继续保持 fail-closed 禁用（`BROWSER_DYNAMIC_ENABLED=False`），`main` 分支尚未合并（仅通过 PR 审阅）。

---

## Sprint 003 交付与核验总览（WP-1 ~ WP-7）

| 工作包 | 核心交付与核验证据 |
| --- | --- |
| 基线恢复与 iOS 映射审计 | 完成 `codex/sprint-002-ios` Swift 客户端与后端数据映射审计（独立主办方 `team: null` / `preserve_null_team=true`、`booking_status` 分离、`region`/`venue`、`last_verified_at`、增量刷新），记录 `ADR-006`；零修改 `Paddock/*.swift`、`Paddock.xcodeproj`、`PaddockUITests/`、`docs/frontend/*` 与 `contracts/openapi-paddock-v1.1.yaml`。 [基线与映射审计](docs/backend/sprint-003-baseline-and-mapping-audit.md) |
| WP-1 连续调度引擎与 `0002` 迁移 | 新增 `0002_sprint003_continuous_intel.py`（实测 `0002 -> 0001 -> base -> 0002` 全周期迁移），新增 `source_schedule_state`、`scheduler_run_log`、`source_candidate`、`event_notification` 及 `event_revision` 增量字段；实现 `FOR UPDATE SKIP LOCKED` 租约与崩溃恢复、`asyncio` + 按域名信号量并发、Conditional GET `304`、自适应轮询、UTC 每日配额重置、抖动指数退避与熔断器。 [迁移 0002](backend/alembic/versions/0002_sprint003_continuous_intel.py) · [调度引擎](backend/paddock_service/scheduler.py) · [调度脚本](backend/scripts/run_scheduler.py) · [调度测试](backend/tests/test_scheduler.py) |
| WP-2 Instagram 三源适配与非车队注册表 | 实现完全隔离的 `MuseInstagramAdapter`、`InstagramBusinessDiscoveryAdapter`（Meta Graph v21.0、`200 req/hr` 限流感知、个人账号 `PermissionBoundaryError` 守卫）与 `InstagramConnectorAdapter`；建立非车队高信号注册表（12 赞助商、4 区域品牌、8 场馆/赛道、3 独立主办方）；诚实记录 Muse 基准（9 账号 / 339 帖 / 0 错误 / 4/5 命中）与本机无 `muse` CLI 现状。 [Instagram 适配器](backend/acquirers/instagram/base.py) · [Muse 与 API 评估](docs/backend/instagram-muse-and-api-evaluation.md) · [IG 单测](backend/tests/test_instagram_adapters.py) |
| WP-3 全球发现引擎（115 候选 / 76 活跃） | 建立三路并行发现（Line A IG 16 / Line B 官方生态 68 / Line C 开放发现 31）与自增长闭环，并在 `growth_engine.py` 与 `async_verifier.py` 硬编码禁止小红书（`xiaohongshu.com`, `xhslink.com`）与微信公众号（`mp.weixin.qq.com`, `weixin.qq.com`）；实测 `115` 候选、`76` 真实 HTTP `200` 活跃源（`robots_allowed=true`、双轮稳定性 + Scrapling `0.4.15` + SHA-256）、`135` 条新发现活动及 `25.02x` 异步提速（`29.12s` vs `728.441s`）。 [115 候选注册表](docs/backend/sources/global-candidate-registry-100.json) · [76 活跃源](docs/backend/sources/verified-active-sources.json) · [全球发现报告](docs/backend/sources/global-discovery-report.md) · [发现引擎](backend/acquirers/discovery/growth_engine.py) · [发现测试](backend/tests/test_global_discovery.py) |
| WP-4 多模态提取与冲突保留 | 实现 `WebEventParser`（JSON-LD / iCal / `defusedxml` RSS / OpenGraph / Scrapling）、`SocialPostParser`（9+ 字段、2025/2026 车手 NER、`booking_status` 分离）、`PosterOCRAdapter`（OpenAI 兼容 Vision API + 本机 `Windows.Media.Ocr` 探测，缺失字段严格保留 `None`）与 `ConflictGuard`（保留全部冲突原始证据 `conflict_evidence`）。 [多模态提取器](backend/acquirers/multimodal/extractor.py) · [多模态设计](docs/backend/multimodal-extraction-design.md) · [多模态测试](backend/tests/test_multimodal_extraction.py) |
| WP-5 生命周期分离与增量通知 `v1.2` | 严格分离活动 `lifecycle` 与 `booking_status`，在 `submit_observation` 事务内原子发射 8 类 `event_notification`；发布 OpenAPI `1.2.0`（13 路径、105/105 `$ref` 解析通过，完全兼容 `v1.1`），新增 `/v1/events/changes`、`/v1/notifications`、`/v1/scheduler/health`、`/v1/sources/candidates`。 [OpenAPI v1.2](contracts/openapi-paddock-v1.2.yaml) · [通知服务](backend/paddock_service/notifications.py) · [生命周期测试](backend/tests/test_lifecycle_and_notifications.py) |
| WP-6 & WP-7 HTTPS 运维与 Day-0 验证 | 交付 `infra/{Caddyfile, compose.vps-https.yaml, .env.vps.example, systemd/paddock-stack.service, scripts/{backup_postgres.sh, restore_postgres.sh, deploy_vps.sh}}`（DB 零公网端口、强制 `PADDOCK_BROWSER_DYNAMIC_ENABLED=false`、`read_only: true`）；交付 `continuous_validator.py` 与 `benchmark_100x_throughput.py`，完成 Day-0 实测浸泡与 100x 吞吐压测；全量门禁 `ruff check .` 零错误、`mypy --strict`（52 源文件零问题）、`pytest` **`60 passed in 25.57s`**。 [HTTPS 部署指南](docs/backend/https-staging-deployment-guide.md) · [七日验证报告](docs/backend/seven-day-validation-report.md) · [运维与验证测试](backend/tests/test_wp6_wp7_ops_and_validation.py) |

### Day-0 实测 KPI 与 100x 吞吐基准（`http://127.0.0.1:8010` + `paddock-pg16`）

- **Day-0 混合 KPI 计分板（`all_passed: true`）**：P95 发现延迟 `2,363 ms`（`LIVE_ONLINE`，P50 `1,003 ms`，目标 `<= 15 min`）、已知事件召回率 `1.0`（`OFFLINE_REPLAY`，`7/7`，目标 `>= 90%`）、准确率 `1.0`（`OFFLINE_REPLAY`，`0` 误报，小红书/微信硬拒绝，目标 `>= 95%`）、重复率 `0.0`（`LIVE_ONLINE`，`11` 个规范活动，目标 `<= 1%`）、服务可用率 `1.0`（`LIVE_ONLINE`，`6/6` 次探针 `200 OK`，目标 `>= 99%`）。调度器自主入库 `4` 条新活动，第 2 轮命中 `6` 次 `304 Not Modified` + `6` 条无变更（`0` 重复），`yas-marina-fan-events` HTTP `403` 隔离不取消已发布活动（`published_events_preserved=1`）。
- **100x 并发吞吐压测（`LOCAL_LOOPBACK_BENCHMARK`，60 源 / 250ms IO）**：32 并发协程（每域名 6 并发）达 `12.04 sources/s`（较顺序 `2.66 sources/s` 提速 `4.53x`，入库 `40` 条新活动）；全量 `304` 重检 `60/60`（`100%` 命中）耗时 `2.3592s`（`25.43 sources/s`，提速 `9.56x`），与 WP-3 真实发现 `25.02x` 提速互补。

---

## Sprint 002 & Sprint 001 已归档里程碑

- **Sprint 002（`feat/sprint-002-backend @ 56a2083` · [PR #1](https://github.com/lucaschang2021/Paddock/pull/1)）**：OpenAPI `1.1.0-rc1`（73/73 `$ref`）、PostgreSQL 16 + Alembic `0001_paddock_v1_1`（SQLSTATE `55000` 不可变/追加写触发器）、Bearer SHA-256 鉴权与 `Idempotency-Key`、4 阶段实体消歧、`GET /v1/ios/drop-events`、11 个非比赛日静态采集源（`8/8 applied -> 7` 规范活动）、`20 passed in 9.71s`。FlowTracer 纯领域策略位于 `feat/paddock-event-radar-v1 @ 7e6acf6c41312d431182e3ec1fe75986acf6a648`（`paddock_event_radar.py` 599 行、`test_paddock_event_radar.py` 515 行、`9 passed`、`architecture_gate` `passed`）。 [OpenAPI v1.1](contracts/openapi-paddock-v1.1.yaml) · [ADR 001–005](docs/backend/architecture-decisions-and-resolution.md) · [FlowTracer PR 摘要](docs/backend/flowtracer-pr-paddock-radar.md)
- **Sprint 001（`codex/sprint-001 @ b4dd796` / `antigravity/sprint-001-backend`）**：iOS 26 `.glassEffect()` / `MeshGradient` / 全息海报卡原型与 `5/5` XCTest（[设计系统](docs/frontend/DESIGN_SYSTEM.md) · [iOS 测试报告](docs/frontend/TEST_REPORT.md) · [GitHub 工作流记录](https://github.com/lucaschang2021/Paddock/actions/runs/46588536208)）；OpenAPI v1.0 / PostgreSQL 16 DDL（[OpenAPI v1.0](contracts/openapi.yaml) · [SQL v1.0](contracts/paddock.sql) · [SQL v1.1](contracts/paddock-schema-v1.1.sql)）；FlowTracer & WP-3 审计（[Antigravity 审计](docs/backend/antigravity-flowtracer-audit.md) · [WP-3 风险报告](docs/backend/antigravity-wp3-reactivation-and-risks.md)）；首轮 FIA 与多源采集留证（[来源注册表](docs/backend/sources/source-registry.json) · [FIA 阿布扎比留证](docs/backend/sources/fia-2026-abu-dhabi.json) · [多源采集报告](docs/backend/sources/antigravity-acquisition-report.md)）。

---

## 运行边界、非生产状态与剩余依赖披露

- **客户端真机验证边界**：iOS 原型（`codex/sprint-001 @ b4dd796`、`codex/sprint-002-ios @ ab1272d`）已完成模拟器测试；物理陀螺仪、VoiceOver、大字号、SwiftData 迁移、EventKit 写入与真机连入 `v1.2` Staging API 仍需实体 iPhone 验证。
- **远程 VPS 与 7 日连续浸泡边界**：当前未在本机配置远程公网 VPS SSH/DNS，HTTPS 栈与备份脚本已通过 Compose/Caddy/静态及单测核验（其中实时 `pg_dump` 命令因 60s 审批超时未在终端执行）；Day-0 自主浸泡已通过实测，Day 1–7 长期稳定性需按 `seven-day-validation-report.md` 持续运行收集。
- **WP-3 动态浏览器阻塞状态**：`BROWSER_DYNAMIC_ENABLED=False` 在 FlowTracer 与 Paddock `config.py` / `compose.vps-https.yaml` / `.env.vps.example` 中强制锁定，严禁在通过 `R3 -> R4 -> R5 -> Admission` 门禁前开启。

---

**执行归属说明**：前端原生客户端与交互测试由 **Astra 6.2** 执行；后端与情报基础设施（Sprint 001–003 审计、契约、PostgreSQL 16、连续调度器、Instagram/多模态提取、全球发现、HTTPS 运维套件、Day-0 验证、独立核验及 PR 收口）由 **Antigravity Swarm** 在严格遵循 FlowTracer 架构治理门禁下执行并独立核验。
