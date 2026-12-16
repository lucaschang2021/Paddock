# Paddock v2.0 Living Continuity & Operational Handoff State

**Last Updated:** `2026-12-16`  
**Status:** Production API **LIVE** (`https://paddock-api.vercel.app`), Open-Web/Official 16-Hub Adaptive Auto-Publish **LIVE**, `$0` Cloudflare Edge Watchdog **LIVE** (`https://paddock-radar-cron.paddock-radar-intel.workers.dev/status`), iOS Live Prod Readback + 7-Point Consumer Suite **GREEN**, Muse v3 Cloud Direct Drop-In **READY FOR `muse.ai`**.

---

## 1. Authoritative Branches & Commit SHAs

| Component | Branch | Authoritative SHA | Worktree / Notes |
|---|---|---|---|
| **Backend & Intelligence** | `origin/neon/paddock-live-v2` | `29e3457` *(+ this handoff update)* | `D:\Paddock\.worktrees\neon-live-backend` — strict superset of `8761e4e` & `bcac958` (see [`BRANCH_RECONCILIATION_AND_BASELINE.md`](BRANCH_RECONCILIATION_AND_BASELINE.md)). |
| **Native iOS 26 Client** | `origin/neon/ios-live-v2` | `0b734b1` *(prior: `1402f8d`, `0953c84`, `ccb2f5a`, `e515b7e`)* | `D:\Paddock\.worktrees\neon-live-ios` — forked from `codex/atelier-3d @ 5e37975`. |
| **Workflow Dispatch Host** | `origin/main` | `2053782` | Synced `.github/workflows/paddock-intelligence-loop.yml` (`13,43 * * * *` + `--state-db` SQLite cache) & `paddock-watchdog.yml` (`27 * * * *`) checking out `ref: neon/paddock-live-v2`. |

---

## 2. Live Production Deployment, Rollback & `$0` Cloudflare Edge

- **Live API URL**: `https://paddock-api.vercel.app` (Vercel project `paddock-api`, `migration_head=0003_producer_tokens`, `X-Paddock-Review-Policy: muse-hmac-v1`)
- **Active Production Deployment**: `dpl_49SzNn8HDLVbZJzHUaGB1HJCNWTk` (from `29e3457`)
- **Instant 1-Click Rollback Targets** *(zero DDL downgrade — all on `0003_producer_tokens`)*:
  - `dpl_2jriXZNHTyssFRVvN9usikptwnvt` (`9b70618`)
  - `dpl_GgyM117wtQMDvHxhuiG8iTcCzD29`
- **Auto-Deploy Guard**: Vercel `commandForIgnoringBuildStep` = `test -f backend/vercel_entry.py && exit 1 || exit 0` (active; verified `main @ 2053782` left prod untouched at `200 OK`)
- **Bootstrapped Sources**: `16` total (`7` active `enabled=true`: `muse-official-cloud`, `muse-instagram-cloud`, `muse-xiaohongshu-cloud`, `muse-douyin-cloud`, `muse-threads-cloud`, `paddock-official-web-radar`, `paddock-news-rss-radar`; `9` passive catalog seeds `enabled=false`; 5 newly verified hosts added to `ALLOWLISTED_OFFICIAL_HOSTS`).
- **Live `$0` Cloudflare Edge Watchdog**: `https://paddock-radar-cron.paddock-radar-intel.workers.dev/status` (`*/15 * * * *`, account `f7a5c5df1b5fda33c01e8659e1841cb9`; source in `infra/cloudflare-radar-cron/`).
  - Live probe JSON verified `200 OK`: `ready_http=200`, `ready_ok=true`, `migration_head="0003_producer_tokens"`, `scheduler_http=200`, `healthy_sources=2`, `degraded_sources=0`, `total_runs_24h=8`, `events_http=200`, `event_count_sample=6`, `gh_dispatch_configured=false`, `alert_webhook_configured=false`.
  - Setting optional `GH_DISPATCH_TOKEN` (fine-grained Actions-only PAT) enables guaranteed Cloudflare-to-GitHub 30m `workflow_dispatch` triggers.

---

## 3. Out-of-Band Secret File Locations (Zero Values Stored Here)

Local credential directory (outside Git, never print contents):
- `C:\Users\liuj\.paddock-secrets\admin_token.txt` — `PADDOCK_ADMIN_TOKEN` (set in Vercel prod)
- `C:\Users\liuj\.paddock-secrets\muse_review_key.txt` — `PADDOCK_MUSE_REVIEW_KEY` (set in Vercel prod)
- `C:\Users\liuj\.paddock-secrets\gh_radar_token.txt` — Scoped to `paddock-news-rss-radar` + `paddock-official-web-radar` (set in GitHub Secret `PADDOCK_PRODUCER_TOKEN`)
- `C:\Users\liuj\.paddock-secrets\muse_cloud_token.txt` — Scoped to all 5 `muse-*-cloud` sources (awaiting paste into `muse.ai`)

---

## 4. Verified CI, Audits & Live Production Proof

- **PG16 Backend CI (`backend-ci.yml`)**: Run `49828899896` — **278/278 passed** (`postgres:16-alpine`, Python 3.12).
- **macOS 26 / iOS 26 Simulator CI (`ios-simulator.yml`)**: Run `49826092210` (`origin/neon/ios-live-v2 @ 0b734b1`) — **GREEN**: `35/35 PaddockReaderTests` (incl. live prod `PublishedReaderTests` + 7-point consumer/revision/withdrawal/recovery test) + `2/2` UI tests (`DiscoverFlowTests/testAtelier` & `RadarFlowTests/testPublishedDiscoverCompletesWithoutSampleFallback`).
- **Live Cloud Intelligence (`paddock-intelligence-loop.yml`)**: Run `49830099461` (`60s` **SUCCESS**, SQLite adaptive scheduler + change-tracker cache active):
  - `GET /v1/events?limit=50`: **`6` pure official events** (`0` duplicates, `0` Barilla / Nov-2026 leaks).
  - **NEW Event**: `28d12913-5e24-4467-ab16-69b6e9dccd9c` (`rev=1`, Madrid — *Official F1® Watch Parties | F1® en Directo en España*).
  - **REAL Revision**: `6f10f2f5-170e-478c-8ccd-475c9cefb506` bumped **`rev 1 -> 2`** (*Williams announce 2027 season launch and livery reveal date*, London, `2027-02-08`, adding `drivers=['Alex Albon', 'Carlos Sainz']`).
  - **Clean Non-Destructive Withdrawals**: `6036b596` (Barilla) & `81e49046` (past LV GP) cleanly withdrawn (`seq 12, 13`).
  - `GET /v1/events/changes?since_seq=11`: **`head_seq=15`** (`seq=12` `event_cancelled` `6036b596`, `seq=13` `event_cancelled` `81e49046`, `seq=14` `event_created` `28d12913`, `seq=15` `schedule_revised` `6f10f2f5`).
  - `GET /v1/scheduler/health`: `healthy_sources=2` (`paddock-official-web-radar` & `paddock-news-rss-radar`, `last_status="success"`, `runs_24h=4` each), `stale_sources=5` (`muse-*-cloud` awaiting `muse.ai`), `degraded_sources=0`, `total_runs_24h=8`.
- **Honest Audits on Record**:
  - Native APNs & background refresh audit: [`docs/ios/IOS_LIVE_AND_APNS_AUDIT.md`](../ios/IOS_LIVE_AND_APNS_AUDIT.md) (system-level APNs does not exist yet; foreground/resume/reconnect/SwiftData + local `UNUserNotificationCenter` verified).
  - 50-target live platform access matrix: [`docs/backend/PLATFORM_ACCESS_MATRIX_LIVE.md`](PLATFORM_ACCESS_MATRIX_LIVE.md) (`open_http_ok=27`, `rss_ok=6`, `waf_or_bot_blocked=10`, `login_wall=5`, `http_error=2`).

---

## 5. Exact Next Steps for 72h -> 168h Continuous Acceptance

1. **Activate `muse.ai` Cloud Direct (1-Step Drop-In)**: Drop `backend/scripts/muse_cloud_direct_bundle.py` (v3) into `muse.ai` `/workspace/paddock/` + configure `PADDOCK_MUSE_TOKEN` from `C:\Users\liuj\.paddock-secrets\muse_cloud_token.txt` per [`docs/backend/MUSE_CLOUD_DIRECT_PACK.md`](MUSE_CLOUD_DIRECT_PACK.md).
2. **Optional Cloudflare -> GitHub Dispatch Backup**: Set scoped `GH_DISPATCH_TOKEN` (fine-grained Actions-only PAT) + optional `ALERT_WEBHOOK_URL` on Cloudflare Worker `paddock-radar-cron` if GitHub off-peak cron (`13,43 * * * *` / `27 * * * *`) ever skips.
3. **Collect 72h -> 168h Real Acceptance Evidence**: Archive `paddock-watchdog.yml` artifacts (`watchdog-snapshot.json`) + CF Worker `/status` snapshots to verify:
   - `verify_live_pipeline.py --probe-prod` exits **`0`** (`healthy_sources == enabled_sources`, `degraded_sources == 0`, `events >= 1`).
   - `>= 98%` scheduled run continuity across 72h / 168h with zero manual interventions.
   - Real revisions (`booking_status`, dates, cancellations) reflected end-to-end on iOS with `0` active booking CTAs on cancelled events and `>= 95%` live precision.
