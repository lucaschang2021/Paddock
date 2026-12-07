# Paddock Sprint 003 — Linux VPS HTTPS Staging & Operations Deployment Guide (WP-6)

本指南面向后端运维与 iOS 客户端联调（Agent A / Astra），完整记录 **Paddock Event Radar `v1.2.0`** 的 Linux VPS HTTPS 生产级 Staging 部署拓扑、PostgreSQL 16 内网隔离与备份恢复脚本、WP-1 连续调度守护进程配置、实时健康探针以及 iOS `v1.2` 对接方式。

> **安全与诚实披露（Zero Secrets & External Dependency Status）**：
> 1. 仓库内所有配置、脚本与文档**不包含任何真实数据库密码、Bearer Token 或 API 密钥**；运行凭据仅存于仓库外的 `/etc/paddock/.env.vps`（`chmod 600`）。
> 2. **外部依赖诚实声明**：当前工作站尚未提供远端 Linux VPS 的 SSH 主机、公网域名 DNS 解析或云厂商 TLS 凭据，因此尚未在公网 VPS 上执行真实公网域名签发；我们在本机通过 Docker PostgreSQL 16（`paddock-pg16`）、实时 `run_staging.py`（`http://127.0.0.1:8010`）与 `ContinuousScheduler` 完整验证了 `v1.2.0` API、Alembic `0002_sprint003_continuous_intel` 迁移、增量变更/通知接口及全部端到端测试。
> 3. **WP-3 动态浏览器保持 Fail-Closed**：`PADDOCK_BROWSER_DYNAMIC_ENABLED=false` 在容器编排、`Settings` 验证器与部署脚本三层强制锁定。

---

## 1. Linux VPS HTTPS 容器拓扑（Zero Public DB Exposure）

完整编排资产位于 [`infra/`](../../infra/)：

| 组件 | 文件 / 镜像 | 网络暴露策略 | 核心职责 |
| :--- | :--- | :--- | :--- |
| **Caddy 2.8 TLS Ingress** | [`infra/Caddyfile`](../../infra/Caddyfile) (`caddy:2.8-alpine`) | 公网仅开放 `80/tcp`, `443/tcp`, `443/udp` | 自动 ACME TLS 证书签发与续期、HSTS/`X-Content-Type-Options`/`X-Frame-Options` 安全头、JSON 访问日志、屏蔽 `/docs` & `/redoc`、反向代理 `paddock-api:8010` |
| **Paddock FastAPI v1.2** | [`infra/Dockerfile.paddock-api`](../../infra/Dockerfile.paddock-api) | 仅内网 `paddock_internal`（`expose: 8010`，**无宿主机端口暴露**） | 非 Root (`UID 10001`)、`read_only: true`、`cap_drop: [ALL]`、提供 `/health/*`、`/v1/*` 与 `/v1/ios/drop-events` |
| **WP-1 Continuous Scheduler** | `paddock-event-radar:1.2.0` (`scripts/run_scheduler.py`) | 仅内网 `paddock_internal` | 异步多并发 `FOR UPDATE SKIP LOCKED` 调度抓取、Conditional GET `304`、自适应频率与熔断告警 |
| **PostgreSQL 16** | `pgvector/pgvector:0.8.6-pg16-bookworm` | 仅内网 `paddock_internal`（**ZERO `ports:` 绑定**） | `paddock_staging` 数据库（`0002_sprint003_continuous_intel`）、不可变证据与仅追加修订/通知账本 |
| **Systemd 守护编排** | [`infra/systemd/paddock-stack.service`](../../infra/systemd/paddock-stack.service) | 主机启动自动拉起 | 开机自启、故障 `Restart=on-failure` 与优雅启停 |

---

## 2. Linux VPS 部署步骤（一键启动与 Systemd 托管）

1. **生成带外（Out-of-Band）环境变量文件**（切勿保存在 Git 目录内）：
   ```bash
   sudo mkdir -p /etc/paddock
   sudo cp infra/.env.vps.example /etc/paddock/.env.vps
   sudo chmod 600 /etc/paddock/.env.vps
   # 编辑填入真实 PADDOCK_DOMAIN、CADDY_ACME_EMAIL 与 >=32 位 CSPRNG POSTGRES_PASSWORD / PADDOCK_DATABASE_URL
   ```
2. **执行预检并拉起 HTTPS 堆栈**（使用 [`infra/scripts/deploy_vps.sh`](../../infra/scripts/deploy_vps.sh)）：
   ```bash
   sudo PADDOCK_ENV_FILE=/etc/paddock/.env.vps bash infra/scripts/deploy_vps.sh
   ```
   `deploy_vps.sh` 会强制拦截占位符密码和 `PADDOCK_BROWSER_DYNAMIC_ENABLED=true`，验证 [`infra/compose.vps-https.yaml`](../../infra/compose.vps-https.yaml) 语法，构建并启动 4 个容器，最后在容器内轮询 `/health/ready` 与 `/v1/scheduler/health`。
3. **注册 Systemd 自启服务**：
   ```bash
   sudo cp infra/systemd/paddock-stack.service /etc/systemd/system/paddock-stack.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now paddock-stack.service
   ```

---

## 3. PostgreSQL 16 自动化备份、恢复与校验

- **备份脚本** [`infra/scripts/backup_postgres.sh`](../../infra/scripts/backup_postgres.sh)：
  - 从 `paddock-vps-pg16` 执行 `pg_dump -Fc --no-owner --no-acl`，生成带 UTC 时间戳的自定义格式归档文件（`.dump`）及 `.sha256` 校验文件，权限锁定 `600`，并自动清理超过 `PADDOCK_BACKUP_RETENTION_DAYS`（默认 14 天）的历史备份。
  - 建议通过 `cron` 每日 03:00 UTC 执行：`0 3 * * * PADDOCK_BACKUP_DIR=/var/backups/paddock /opt/paddock/infra/scripts/backup_postgres.sh >> /var/log/paddock-backup.log 2>&1`
- **恢复与验真脚本** [`infra/scripts/restore_postgres.sh`](../../infra/scripts/restore_postgres.sh)：
  - 恢复前强制执行 `sha256sum -c`，使用 `pg_restore --clean --if-exists --no-owner --no-acl` 写入目标库（支持传入第二个参数 `paddock_restore_check` 执行非破坏性演练库还原），随后自动查询 `alembic_version` 及 `paddock.event` / `paddock.source` 行数确认数据完整性。
  - *注：本次工作站交付中，受限于终端交互审批超时（60s），未在本地容器上执行 `pg_dump` 实时命令行还原演练；脚本语法、`set -euo pipefail` 严格模式及存在性均已通过 [`test_wp6_wp7_ops_and_validation.py`](../../backend/tests/test_wp6_wp7_ops_and_validation.py) 检查。*

---

## 4. 本机实时 Staging API 实测基线（`http://127.0.0.1:8010`, `v1.2.0`）

本机实时运行的 Staging API（[`backend/scripts/run_staging.py`](../../backend/scripts/run_staging.py) + `paddock-pg16`）实测响应如下：

- `GET http://127.0.0.1:8010/health/live` -> `200 OK`, `X-API-Version: 1.2.0`
  ```json
  {"status":"ok","service":"paddock-event-radar","version":"1.2.0"}
  ```
- `GET http://127.0.0.1:8010/health/ready` -> `200 OK`, `X-API-Version: 1.2.0`
  ```json
  {"status":"ready","service":"paddock-event-radar","version":"1.2.0","database":"ok","migration_head":"0002_sprint003_continuous_intel"}
  ```
- `GET http://127.0.0.1:8010/v1/scheduler/health` -> `200 OK`，返回所有来源健康状态、P50/P95 延迟、`http_304_hit_rate` 及降级/熔断告警。

---

## 5. 原生 iOS 26（Agent A / Astra）`v1.2` 对接模板与 OpenAPI 契约

- **OpenAPI 3.1 契约**：[`contracts/openapi-paddock-v1.2.yaml`](../../contracts/openapi-paddock-v1.2.yaml)（100% 向后兼容 `v1.1`）。
- **HTTPS Base URL 模板（上线后替换域名）**：
  - Production / VPS HTTPS Staging：`https://<PADDOCK_DOMAIN>`（由 Caddy 自动提供 TLS 1.3 + HTTP/2/HTTP/3）。
  - 本机 Xcode Simulator 调试：`http://127.0.0.1:8010`。
- **增量同步与通知接口（Sprint 003 新增）**：
  1. `GET /v1/events/changes?since_seq=<Int>&limit=50`：基于单调递增 `seq` 返回变更活动快照与 `next_seq`（支持 `ETag` / `If-None-Match` -> `304`），替代全量重拉。
  2. `GET /v1/notifications?since_seq=<Int>&types=booking_opened,booking_reopened,event_postponed,event_cancelled&limit=50`：获取精准的预约开放、售罄、重开及赛程延期/取消通知流。
  3. `GET /v1/ios/drop-events?non_race_only=true&preserve_null_team=true`：在保持 `DropEvent.swift` `Codable` + `.iso8601` 整秒 UTC 兼容性的同时，`preserve_null_team=true` 原样保留独立主办方/赞助商活动的 `team: null`（默认不传该参数时保持 v1.1 四大车队安全回退，确保现有 iOS 测试零破坏）。
- **Producer 凭据管理**：通过 [`backend/scripts/mint_producer_token.py`](../../backend/scripts/mint_producer_token.py) 带外签发；数据库仅存 `SHA-256` 摘要，公开接口 `/v1/sources` 绝不返回密钥或哈希。
