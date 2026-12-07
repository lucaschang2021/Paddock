# Paddock Sprint 003 — Continuous Validation Harness, 100x Benchmark & Day-0 Soak Report (WP-7)

本报告汇总 **Sprint 003 WP-7 连续验证基座** 的自动化 KPI 评测框架、真实 PostgreSQL 16 + Live HTTPS Day-0 自主调度浸泡结果、60 源本地回环吞吐量压测结果，以及后续 7 天连续无人值守运行的诚实边界与采集计划。

> **测量口径与诚实标签声明**：
> - `LIVE_ONLINE`：对真实外部 HTTPS 来源站点及本机实时 `paddock-pg16` + `http://127.0.0.1:8010` API 执行的真实网络/数据库实测数据。
> - `OFFLINE_REPLAY`：基于固定 Ground-Truth 样本集（含多模态海报 OCR、Instagram 贴文、JSON-LD、iCal、RSS 及小红书/微信硬拦截负样本）的可重复回归评测。
> - `LOCAL_LOOPBACK_BENCHMARK`：针对本机回环 HTTP 服务器（模拟公网 RTT）与真实 PostgreSQL 16 `ContinuousScheduler` 的并发吞吐量压测。
> - **7 天日历周期声明**：Sprint 003 交付日为 **Day-0**；下文提供的实测数据为真实 **Day-0 Live Soak** 数据，完整 7×24 小时跨天稳定性统计需由部署后的连续调度器按本文第 4 节计划自动累积，**绝不提前虚报 7 天历史结果**。

---

## 1. WP-7 五大 KPI 验收记分卡（Day-0 实测）

通过 [`backend/scripts/continuous_validator.py`](../../backend/scripts/continuous_validator.py) 执行真实 Day-0 混合验证（`--max-sources 12` 自主调度浸泡 + 10 项多模态 Ground-Truth 回放）：

| KPI 指标 | 目标阈值 | Day-0 实测值 | 测量模式标签 | 达标判定 |
| :--- | :--- | :--- | :--- | :--- |
| **1. P95 发现延迟** | `<= 15 分钟` (`900,000 ms`) | **`2,363 ms`** (`2.36s`, P50=`1,003 ms`) | `LIVE_ONLINE` | **PASS** |
| **2. 已知活动召回率** | `>= 90%` (`0.90`) | **`100.0%`** (`1.0`, `7/7` 正样本) | `OFFLINE_REPLAY` | **PASS** |
| **3. 信息准确率（Precision）** | `>= 95%` (`0.95`) | **`100.0%`** (`1.0`, `0` 误报 / `0` 违禁源放行) | `OFFLINE_REPLAY` | **PASS** |
| **4. 重复活动率** | `<= 1%` (`0.01`) | **`0.0%`** (`0.0`, `11` 规范化活动无重复) | `LIVE_ONLINE` | **PASS** |
| **5. 服务可用性（Uptime / Readiness）** | `>= 99%` (`0.99`) | **`100.0%`** (`1.0`, `6/6` 核心接口探针 `200 OK`) | `LIVE_ONLINE` | **PASS** |

> 全部 5 项 WP-7 KPI 在 Day-0 混合基线测试中均已通过（`all_passed: true`）。

---

## 2. Day-0 Live Autonomous Soak 实测明细（`LIVE_ONLINE`）

在**零人工调用 `POST /v1/observations`** 的条件下，由 `ContinuousScheduler`（`FOR UPDATE SKIP LOCKED` 租约 + `HostPolitenessPool` + `DefaultHttpSourceHandler` + `WebEventParser`）对从 WP-3 [`verified-active-sources.json`](sources/verified-active-sources.json) 选取的 `12` 个实时来源执行两轮自主调度：

1. **Cycle 1（自主抓取与增量发布）**：
   - `leased`: `13`（含库内待检来源）；`success`: `6`，`not_modified`: `6`，`failed`: `1`（`yas-marina-fan-events` 上游根路径返回 HTTP `403`，触发 `source_fetch_failure_isolated`，日志明确记录 `published_events_preserved=1`，已发布活动零篡改）。
   - 新增真实发现活动并落库 PostgreSQL 16（含 `Autosport F1`、`Barber Vintage Motorsports Museum`、`Miami GP Autodrome` RSS 发现流），同步原子生成 `4` 条 `event_notification` 记录。
2. **Cycle 2（Conditional GET `304` 与幂等复检）**：
   - `leased`: `12`；`not_modified`: `6`（HTTP `304 Not Modified` 快速路径命中），`success`: `6`（内容 SHA-256 哈希去重跳过），`failed`: `0`，`new_events`: `0`，实现 **零重复活动生成（`0` duplicates）**。
3. **Staging HTTP API 对外验证（`http://127.0.0.1:8010`）**：
   - `/health/live`, `/health/ready`, `/v1/scheduler/health`, `/v1/events/changes?since_seq=0`, `/v1/notifications?since_seq=0`, `/v1/ios/drop-events?preserve_null_team=true` 全部返回 `200 OK`（`6/6`）；
   - Staging 库当前共有 `11` 个规范化活动（7 个 Sprint 002 WP-5 活动 + 4 个 Sprint 003 自主抓取活动），`12` 条来源别名，`4` 条增量通知，`http_304_hit_rate = 0.3455`，整体调度器状态 `healthy`。

---

## 3. 100x 高并发吞吐量压测（`benchmark_100x_throughput.py` & WP-3 实网发现）

### 3.1 真实互联网全球来源异步验证吞吐量（WP-3 `LIVE_ONLINE`）
来自 [`verified-active-sources.json`](sources/verified-active-sources.json) 的真实公网实测数据：
- **探测规模**：`115` 个候选来源中执行了 `99` 个真实 HTTP 端点探测（含 `robots.txt` 检查 + 双轮稳定性校验 + Scrapling `0.4.15` 解析），产出 **`76` 个稳定活跃源** 与 **`135` 条新发现活动**。
- **实测加速比**：异步并发总耗时 **`29.12s`** vs 串行累计估算耗时 **`728.441s`** -> **`25.02x` 真实网络加速**。

### 3.2 `ContinuousScheduler` PostgreSQL 16 并发压测（`LOCAL_LOOPBACK_BENCHMARK`）
通过 [`backend/scripts/benchmark_100x_throughput.py`](../../backend/scripts/benchmark_100x_throughput.py) 对 `60` 个独立来源（分布于 10 个逻辑主机、12 个城市锁分片，模拟 `250 ms` 公网 RTT）在真实 PostgreSQL 16 上运行实测：

| 阶段 | 并发配置 | 测试源数 | 耗时 (s) | 吞吐量 (sources/sec) | 对比基线加速比 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **串行基线** | `max_concurrency=1`, `per_host=1` | `5` | `1.8811s` | `2.66/s` | `1.00x` | 60 源全串行估算 `22.57s` |
| **并发调度写入** | `max_concurrency=32`, `per_host=6` | `55` | `4.5667s` | **`12.04/s`** | **`4.53x`** | `40` 个独立新活动并发入库 PG16（`pg_advisory_xact_lock` 无冲突并发提交） |
| **Conditional GET `304` 复检** | `max_concurrency=32`, `per_host=6` | `60` | `2.3592s` | **`25.43/s`** | **`9.56x`** | **`60/60` (`100%`) `304 Not Modified` 命中** |

> 结论：全库写入吞吐量受单机 Docker PostgreSQL 16 事务提交延迟约束仍达 `12.04 sources/s`（`4.53x`），而在高命中率的 `304` 增量巡检路径下可进一步跃升至 `25.43 sources/s`（`9.56x`），配合 WP-3 异步发现引擎（`25.02x`）彻底消除了串行长尾阻塞。

---

## 4. 7 天连续浸泡运维自动化采集计划（Day 1 – Day 7）

在 Linux VPS 部署（[`infra/compose.vps-https.yaml`](../../infra/compose.vps-https.yaml)）上线后，按以下计划自动采集完整 7 天连续运行证据：

1. **连续调度运行**：`paddock-scheduler` 容器以 `--tick-seconds 30 --batch-size 32` 持续运行，依据 `source_schedule_state` 自适应间隔（`120s`–`21600s`）与 UTC 午夜预算重置自动抓取 76+ 活跃来源。
2. **每日定时 KPI 快照**：通过 systemd timer 或 cron 每 24 小时执行一次快照并持久化至 `/var/log/paddock/validation/`：
   ```bash
   0 0 * * * docker exec paddock-vps-api python scripts/continuous_validator.py \
     --base-url http://127.0.0.1:8010 \
     --output-json "/var/log/paddock/validation/day_$(date -u +\%Y\%m\%d).json"
   ```
3. **每日告警与巡检门槛**：
   - 任何单源连续失败 `>= 5` 次触发熔断（`circuit_open`）并经 SSRF 防护 Webhook 发送告警；
   - 连续 7 天每日校验：`uptime_rate >= 0.99`、`duplicate_rate <= 0.01`、`p95_discovery_latency_ms <= 900000`、`http_304_hit_rate` 稳定提升且零未隔离故障导致已发布活动被误取消。
