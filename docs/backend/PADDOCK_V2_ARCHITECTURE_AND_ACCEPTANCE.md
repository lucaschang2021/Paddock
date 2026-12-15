# Paddock Event Radar v2.0 — Architecture Decision Record & Real-World Acceptance Protocol

**Status:** Canonical v2.0 Specification (`neon/paddock-live-v2` + `neon/ios-live-v2`)  
**Supersedes:** Multi-hop `trycloudflare` drop (`muse_dispatch.py` / `muse_drop.py` / `muse_intake.py`), `sprint-003a-receiver` (`v1.3` / `0004_producer_contract_v1`), FlowTracer `paddock_event_radar.py` fork, and standalone in-memory `swarm-core-07/candidate_merge.py`.  
**Operating Cost Cap:** `$0.00 / month` incremental infrastructure cost.

---

## 1. Why v1.x Failed Live Unattended Delivery

1. **Synthetic Green Theater vs. Dead Production**: Local/offline suites passed while `https://paddock-api.vercel.app` held `0` live events, `1` enabled source (`muse-instagram-cloud`), and `0` scheduler runs over 5+ days (`docs/backend/FULL_STACK_AUDIT_2026-12-12.md`), while `/v1/scheduler/health` falsely reported `"healthy"`.
2. **Unwired Scheduler Parser**: `backend/scripts/run_scheduler.py` instantiated `DefaultHttpSourceHandler()` with `parser=None`, causing every HTTP `200` to fail with `parser_not_configured` and every `304` to fail with `unverified_304` (`backend/paddock_service/scheduler.py`).
3. **5-Hop Direct Ceremony & Human HMAC Bottleneck**: Direct Muse Cloud delivery relied on ephemeral `*.trycloudflare.com` tunnels (`900s` window, `4096 B` cap) and offline laptop `X-Paddock-Review` HMAC signing (`review_muse.py`), starving unattended delivery and leaving direct pushes stuck in `needs_review` with no review resolution API.
4. **Split-Brain Contracts & Unwired Intelligence**: Three incompatible merge/ingest implementations existed (`paddock_service` v1.2, `003a` v1.3 whose `ProducerEventEnvelope` failed Muse's `paddock-event/1` with 11 errors, and in-memory `swarm-core-07/candidate_merge.py`). Meanwhile `rss_ical_discovery.py` suffered severe noise pollution (F1 race recaps, motorcycle events, generic hotel openings), `web_search_discovery.py` never executed live queries, and `instagram/base.py` / `growth_engine.py` contradicted `REVIEWED_FEEDS` by hard-blocking `xiaohongshu.com`.
5. **iOS Dual-Fetch & Fragile All-or-Nothing Decode**: `codex/sprint-002-ios` and `003-c` stitched `/v1/ios/drop-events` + `/v1/events`; `codex/atelier-3d` (`5e37975`) moved to canonical `/v1/events` + `/v1/events/changes`, but still failed whole pages on a single malformed row or `sources: []`, lacked client-side lifecycle sorting, and had stale-sequence cache traps.

---

## 2. Unified Neon v2.0 Architecture (A + B Synthesis)

```text
  +-----------------------------------+      +---------------------------------------+
  |  Open-Web & Official Radar ($0)   |      |       Muse Cloud Social Edge ($0)     |
  |  GH Actions Cron (every 30 min)   |      |  IG / Threads / XHS / Douyin / Off.   |
  |  - live_radar_cycle.py            |      |  - muse_cloud_client.py (stdlib)      |
  |  - Google/Bing News RSS Search    |      |  - translate_paddock_event_v1()       |
  |  - Official RSS / iCal / JSON-LD  |      |  - SQLite durable outbox + backoff    |
  |  - 2-Stage NonRacePrecisionFilter |      |  - Direct HTTPS push (no tunnels!)    |
  +-----------------+-----------------+      +-------------------+-------------------+
                    |  POST /v1/observations + /v1/producer-runs |
                    +----------------------+---------------------+
                                           v
  +----------------------------------------------------------------------------------+
  |       Paddock Control Plane — Vercel Hobby FastAPI (`paddock_service` v1.2)      |
  |  - Stateless ASGI (zero runtime DDL; Alembic runs out-of-band / CI deploy)       |
  |  - Unified SQL Merge Core (`intelligence.py` + `social_sources.py` + `service.py`|
  |    * UTC-instant date equivalence, CJK<->EN city map, `date_unknown` preserved   |
  |    * Automated Trust Gate: Tier 1-4 or allowlisted official URL auto-publishes;  |
  |      single-source social stays `needs_review` until >=2 corroborations/official |
  |    * Admin Review API: `GET /v1/admin/reviews`, `POST .../resolve`               |
  |  - Honest Health (`/v1/scheduler/health`): `stale` / `degraded` if overdue       |
  |  - Smart `/v1/events` ordering (upcoming scheduled -> postponed -> ended)        |
  +----------------------------------------+-----------------------------------------+
                                           | Neon Free PostgreSQL (`paddock` schema)
                                           v
  +----------------------------------------------------------------------------------+
  |           Native iOS 26 Client (`neon/ios-live-v2` from `codex/atelier-3d`)       |
  |  - Canonical `/v1/events` + `/v1/events/changes?since_seq=` + ETag/304           |
  |  - Per-row tolerant decoding (`sources: []` safe), lifecycle/date sort           |
  |  - Seq-regression cache reset, universal social booking gate, cold-start UX      |
  +----------------------------------------------------------------------------------+
```

### Key Architectural Decisions & Trade-Offs

| Decision | Choice in v2.0 | What Was Rejected & Trade-Off |
|---|---|---|
| **Scheduler Compute** | **$0 GitHub Actions 30-min Cron** running `live_radar_cycle.py` / `run_scheduler.py` | Rejected 24/7 paid VPS (`$5–20/mo`) and Vercel Hobby cron (10–60s serverless timeout). Trades sub-minute polling for 15–30 min cadence + GH cron jitter; adaptive burst polling can be triggered near `booking_at`. |
| **Muse Delivery Protocol** | **Direct HTTPS `POST /v1/observations` + `/v1/producer-runs`** (`translate_paddock_event_v1` in `muse_cloud_client.py`) | Rejected `trycloudflare.com` 5-hop drop (`muse_dispatch`/`drop`/`intake`) and `003a` `v1.3` duplicate envelope. Eliminates tunnel timeouts and 11-field schema drift. |
| **Trust & Verification** | **Automated Trust Gate + Corroboration + Admin Review API** | Rejected mandatory offline laptop `review_muse.py` HMAC on every item. Official Tier 1–4 & verified `official_announcement_url` publish unattended; single social posts stay `needs_review` until `>=2` independent sources corroborate, official match arrives, or admin resolves via API. |
| **Entity Merge Engine** | **Single PG-backed resolver** (`intelligence.py` + `service.py` with `swarm-core-07` invariants + `social_sources.py`) | Rejected separate in-memory `candidate_merge.py` fork and FlowTracer `paddock_event_radar.py`. Single source of truth, zero cross-process state split. |
| **iOS API Surface** | **Canonical `/v1/events` + `/v1/events/changes`** (`codex/atelier-3d` baseline) | Deprecated dual-fetch `/v1/ios/drop-events` stitching from `002`/`003-c`. Halves client sync complexity and respects `limit` pagination. |

### $0 Operating Cost Breakdown

- **API Hosting**: Vercel Hobby (`$0/mo`, `100 GB/mo` bandwidth, stateless FastAPI ASGI).
- **Database**: Existing Neon Free PostgreSQL (`$0/mo`, `0.5 GiB`, isolated `paddock` schema).
- **Scheduled Discovery & CI**: GitHub Actions (`$0/mo`, Ubuntu runners; ~15–30s per 30-min cycle).
- **Social Producer**: Muse Cloud existing persistent runtime + SQLite (`$0` incremental).
- **Optional LLM Stage 2**: Disabled cleanly when `OPENAI_COMPAT_API_KEY` / `GEMINI_API_KEY` are unset (`$0`).

---

## 3. Verified Pre-Merge Evidence (`neon/paddock-live-v2` & `neon/ios-live-v2`)

### 3.1 Automated Backend Verification (Windows Offline Suite)
Executed with `D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe` (no local PostgreSQL 16 service on host; PG16 integration tests run in `.github/workflows/backend-ci.yml`):
- **9-Suite Offline Pytest Run**: **`153 passed, 1 skipped (PG16), 0 failed`** (`3.80s`):
  - `tests/test_v2_backend_core.py`: `56 passed` (social URL validation, CJK<->EN city merge, UTC-instant equivalence, automated trust gate, anti-spoofing, admin review auth, `head_seq`, honest stale health, smart `/v1/events` ordering + v2 keyset cursor, HTTP 304, Muse `paddock-event/1` 5-channel translator + outbox DLQ).
  - `tests/test_v2_live_discovery.py` + `tests/test_global_discovery.py`: `46 passed` (2-stage EN+CJK Non-Race Precision Filter, live News-RSS collector, dual-lane routing, aggregator URL stripping, `429`/`503` backoff + `needs_review_count`, empty env fallback).
  - `tests/test_v2_e2e_acceptance.py`: `24 passed, 1 skipped (PG16)` (all 81 dry-run events validate against `ObservationIn`, host compatibility, uncorroborated `news.google.com` quarantine, `official_url_verified` anti-spoofing, `head_seq` wire parity, 5-channel Muse Direct, `verify_live_pipeline` probe).
  - Existing suites (`test_muse_cloud_client.py`, `test_muse_dispatch.py`, `test_instagram_adapters.py`, `test_multimodal_extraction.py`, `test_vercel_entry.py`): all passing.
- **Core Lint (`ruff check --select E9,F,B,UP`)** across all modified & new Python files: **`0 errors`** (`verify_live_pipeline.py` and `test_v2_e2e_acceptance.py` also pass full `ruff check` with `0` `E501`/`I001` warnings).
- **iOS (`neon/ios-live-v2`)**: Static verification passed across all 7 modified Swift files; requires macOS Xcode (`swift test` + `xcodebuild test`) via `.github/workflows/ios-simulator.yml`.

### 3.2 Real Public Internet Live Dry-Run (`docs/backend/live-radar-dryrun-evidence.json`)
Executed read-only (`--dry-run --include-active-search`, `0` writes):
- **Wall-clock elapsed**: **`24.562 s`**
- **Totals**: **`443` raw items fetched -> `360` filtered noise rejected -> `81` unique F1 non-race events discovered** (`0` race-recap, hotel-PR, or motorcycle leaks).
  - Official poll (`20` verified sources): `19` HTTP `200`, `1` honest `403` (`COTA`), `216/216` noisy items rejected (`13` non-F1 motorsport, `6` on-track session reports, `4` transfer gossip, `3` corporate/hotel PRs, `212` missing activity signal).
  - Active News-RSS search (`20` EN+ZH feeds): `18/20` feeds succeeded (`2` Bing ZH non-XML HTML cleanly isolated), `227` raw -> `144` noise rejected, `2` duplicates dropped -> `81` real EN+ZH non-race F1 events.

### 3.3 Pre-Deployment Production Baseline (`2026-12-15T13:38:31Z`)
`python backend/scripts/verify_live_pipeline.py --probe-prod` against `https://paddock-api.vercel.app` exited **`2` (`all_passed: false`)**:
- `health_live_ready`: PASS (`1.2.0`, `migration_head: 0003_producer_tokens`, `X-Paddock-Review-Policy: null`)
- `scheduler_freshness`: **FAIL** (`status: "healthy"` falsely reported while `total_runs_24h=0` and `muse-instagram-cloud` is `710,825s` / ~8.2 days overdue)
- `events_nonempty_and_ios_compatible`: **FAIL** (`event_count=0 < min=1`)

---

## 4. Production Go-Live Approval Checklist (User Sign-Off Required)

Do **not** push or deploy until the user approves these explicit cutover steps:

1. **Merge Branches & Run CI**:
   - Merge `neon/paddock-live-v2` and `neon/ios-live-v2` into `main` (or release branch).
   - Verify `.github/workflows/backend-ci.yml` (`postgres:16-alpine` full `pytest`, including PG16 E2E tests) and `.github/workflows/ios-simulator.yml` (macOS Xcode 26 `PaddockReaderTests` + `PaddockUITests`) pass green.
2. **Bootstrap Sources & Mint Scoped Tokens (Out-of-Band against Neon PG)**:
   ```powershell
   # 1. Verify Alembic head (already 0003_producer_tokens; no new DDL required)
   $env:DATABASE_URL_UNPOOLED = "<neon-unpooled-url>"
   python -m alembic upgrade head

   # 2. Idempotently register 7 active producers + 9 disabled catalog seeds
   python backend/scripts/bootstrap_sources.py --json

   # 3. Mint out-of-band Bearer tokens (never commit output to Git!)
   python backend/scripts/mint_producer_token.py --source-id paddock-news-rss-radar --label "gh-actions-openweb"
   python backend/scripts/mint_producer_token.py --source-id paddock-official-web-radar --label "gh-actions-official"
   python backend/scripts/mint_producer_token.py --source-id muse-official-cloud --label "muse-cloud-official"
   python backend/scripts/mint_producer_token.py --source-id muse-instagram-cloud --label "muse-cloud-ig"
   # (Optionally mint tokens for muse-xiaohongshu-cloud / muse-douyin-cloud / muse-threads-cloud as enabled)
   ```
3. **Configure Vercel Hobby Env Vars & Deploy `paddock-api`**:
   - Required Vercel env vars: `PADDOCK_DATABASE_URL` (Neon pooled), `DATABASE_URL_UNPOOLED` (optional if `PADDOCK_AUTO_MIGRATE=false`), `PADDOCK_AUTO_MIGRATE=false`, `PADDOCK_ADMIN_TOKEN` (>=32-char secret for `/v1/admin/reviews`), `PADDOCK_MUSE_REVIEW_KEY` (optional >=32-char HMAC secret).
   - Deploy updated `backend/` to `https://paddock-api.vercel.app`.
4. **Configure GitHub Actions Secrets & Variables (`paddock-intelligence-loop.yml`)**:
   - Repository Variable: `PADDOCK_API_BASE_URL=https://paddock-api.vercel.app`
   - Optional Variables: `PADDOCK_OPEN_WEB_SOURCE_ID=paddock-news-rss-radar`, `PADDOCK_OFFICIAL_WEB_SOURCE_ID=paddock-official-web-radar`
   - Repository Secret: `PADDOCK_PRODUCER_TOKEN` (authorized for `paddock-news-rss-radar` and `paddock-official-web-radar` — or dedicated tokens per lane).
   - Trigger `workflow_dispatch` with `dry_run=false` once and inspect the `paddock-live-radar-report-*` artifact.
5. **Wire Muse Cloud Direct Push**:
   - Deploy `backend/acquirers/instagram/muse_cloud_client.py` (+ `paddock_service/social_sources.py` helper or standalone copy) to Muse Cloud `$HOME`.
   - Set `PADDOCK_API_BASE_URL=https://paddock-api.vercel.app`, `PADDOCK_MUSE_TOKEN=<minted-token>`, `PADDOCK_MUSE_STATE_DB=$HOME/.paddock-muse/state.db`.
   - Confirm Muse Cloud runs `enqueue_paddock_event_v1()` + `drain_outbox()` on schedule (with `POST /v1/producer-runs` heartbeat every cycle).
6. **Post-Cutover Read-Only Gate**:
   ```powershell
   python backend/scripts/verify_live_pipeline.py --probe-prod
   ```
   Must exit **`0`** (confirming `events >= 1`, `scheduler_freshness == healthy`, `total_runs_24h >= 1`, `ETag 304`, and zero iOS `WireEvent` decode errors).

---

## 5. Real-World Continuous-Run Acceptance Protocol (72h Gate -> 168h Soak)

### Non-Negotiable Rules (Zero Synthetic Shortcuts)
- **No replay theater**: `prepare_muse_replay`, `muse_drop` tunnels, localhost `250ms` benchmarks, and `REPLAY_ARRIVAL_MS` tags MUST NEVER be reported as production acceptance.
- **No empty-list passes**: Both `verify_live_pipeline.py --probe-prod` and iOS `PublishedReaderTests` MUST **FAIL** if `/v1/events` returns `0` items.
- **Honest provenance & latency**: Separate `OFFLINE_REPLAY` from `LIVE_PRODUCTION`. Discovery latency is measured from external `source_published_at` (or first public appearance) to `EventRevision.published_at`, never from local queue enqueue.

### Acceptance Criteria

| Dimension | 72-Hour Gate | 168-Hour (7-Day) Production Soak |
|---|---|---|
| **Schedule Continuity** | `>= 98%` expected GH Actions + Muse runs in `scheduler_run_log`; zero stale `> 2 * interval` periods | `>= 98%` across all 168h; zero manual restarts or laptop interventions |
| **Live Event Yield** | `>= 3` real non-race F1 events + `>= 1` real revision or multi-source corroboration on prod | Continuous fresh non-race events across official web + social channels |
| **iOS End-to-End Readback** | `HTTPFlowTracerClient` decodes all prod events + `/changes` with matching UUID, `revision`, `sources`, `booking_url` | Clean simulator/device readback across launches, 304 polls, and offline recovery |
| **Live Coverage & Precision** *(vs. human-labeled log of `N >= 15` real announcements)* | Recall `>= 80%`, Precision `>= 95%`, Duplicate rate `<= 1%`, `0` XHS/WeChat leaks, `0` uncorroborated social auto-publishes | Recall `>= 85%`, Precision `>= 95%`, Duplicate rate `<= 1%`, `0` race-recap/hotel-PR leaks |
| **End-to-End Latency** | P50 `<= 30 min`, P95 `<= 60 min` (official RSS/web & scheduled IG) | P50 `<= 30 min`, P95 `<= 60 min` sustained |
| **Fault-Injection Resilience** *(verified on staging before prod)* | Survives 3x `503`/timeout (0 lost, 0 duplicate revisions/notifs), `401` token revocation stops fast + flips health `degraded`, `403`/`422` isolates without mutating published events | Same invariants verified on live incidents in `scheduler_run_log` & `source_fetch_failure` |

### A/B Experiment Decision Rule (if comparing topologies)
Run candidate pipelines for 72h against isolated Neon staging schemas covering the same 20 live sources (10 official web/RSS + 10 Muse social accounts) with **zero manual interventions**. Retain the design that achieves `0` manual interventions, `>= 95%` live precision, `<= 1%` duplicates, and `>= 98%` continuity with the smallest operational surface area and `$0` incremental cost.
