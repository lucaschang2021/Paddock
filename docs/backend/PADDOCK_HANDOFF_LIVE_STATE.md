# Paddock v2.0 Living Continuity & Operational Handoff State

**Last Updated:** `2026-12-16`  
**Status:** Production API **LIVE** (`https://paddock-api.vercel.app`), Open-Web/Official Auto-Publish **LIVE**, iOS Live Prod Readback **GREEN**, Muse Cloud Direct Drop-In **READY FOR USER**, Cloudflare `$0` Cron Orchestrator **READY TO DEPLOY**.

---

## 1. Authoritative Branches & Commit SHAs

| Component | Branch | Authoritative SHA | Worktree / Notes |
|---|---|---|---|
| **Backend & Intelligence** | `origin/neon/paddock-live-v2` | `9b70618` (prior: `f43e626`, `b355548`, `9eab4d5`, `cd46431`, `f9fbfe9`, `9657263`) | `D:\Paddock\.worktrees\neon-live-backend` — supersedes `8761e4e`, `bcac958`, and `003a`. |
| **Native iOS 26 Client** | `origin/neon/ios-live-v2` | `1402f8d` (prior: `0953c84`, `ccb2f5a`, `e515b7e`) | `D:\Paddock\.worktrees\neon-live-ios` — forked from `codex/atelier-3d @ 5e37975`. |
| **Workflow Dispatch Host** | `origin/main` | `e997e52` | Contains `.github/workflows/paddock-intelligence-loop.yml` + `paddock-watchdog.yml` checking out `ref: neon/paddock-live-v2` (iOS Swift source on `main` untouched). |

---

## 2. Live Production Deployment & Rollback

- **Live URL**: `https://paddock-api.vercel.app` (Vercel project `paddock-api`)
- **Active Production Deployment**: `dpl_2jriXZNHTyssFRVvN9usikptwnvt` (from `9b70618`, schema `0003_producer_tokens`, `X-Paddock-Review-Policy: muse-hmac-v1`)
- **Instant 1-Click Rollback Deployment**: `dpl_GgyM117wtQMDvHxhuiG8iTcCzD29` (`0003_producer_tokens` schema is 100% preserved — zero DDL downgrade required)
- **Auto-Deploy Guard**: Vercel `commandForIgnoringBuildStep` = `test -f backend/vercel_entry.py && exit 1 || exit 0` (prevents `main` iOS-only pushes from overwriting backend prod)
- **Bootstrapped Sources**: `16` total (`7` active `enabled=true`: `muse-official-cloud`, `muse-instagram-cloud`, `muse-xiaohongshu-cloud`, `muse-douyin-cloud`, `muse-threads-cloud`, `paddock-official-web-radar`, `paddock-news-rss-radar`; `9` passive catalog seeds `enabled=false`).

---

## 3. Out-of-Band Secret File Locations (Zero Values Stored Here)

Local credential directory (outside Git, never print contents):
- `C:\Users\liuj\.paddock-secrets\admin_token.txt` — `PADDOCK_ADMIN_TOKEN` (set in Vercel prod)
- `C:\Users\liuj\.paddock-secrets\muse_review_key.txt` — `PADDOCK_MUSE_REVIEW_KEY` (set in Vercel prod)
- `C:\Users\liuj\.paddock-secrets\gh_radar_token.txt` — Scoped to `paddock-news-rss-radar` + `paddock-official-web-radar` (set in GitHub Secret `PADDOCK_PRODUCER_TOKEN`)
- `C:\Users\liuj\.paddock-secrets\muse_cloud_token.txt` — Scoped to all 5 `muse-*-cloud` sources (awaiting paste into `muse.ai`)

---

## 4. Verified CI & Live Production Snapshot

- **PG16 Backend CI (`backend-ci.yml`)**: Run `49747596287` — **GREEN** (`postgres:16-alpine`, Python 3.12).
- **Live Cloud Intelligence (`paddock-intelligence-loop.yml`)**: Run `49746641281` — **42s SUCCESS**, published `7` live events (`Williams 2027 Season Launch 2027-02-08`, `F1 Arcade London`, `F1 Arcade Birmingham`, `UK/US Watch Parties`; `head_seq=11`). *(Pre-`9b70618` leaked `6036b596` Barilla & `81e49046` past LV GP can be cleanly retired via `POST /v1/admin/events/{id}/withdraw` once Wave 1 deploys.)*
- **macOS 26 / iOS 26 Live Prod Readback (`ios-simulator.yml`)**: Run `49746980566` — **GREEN** (`34/34 PaddockReaderTests` incl. `PublishedReaderTests` against `https://paddock-api.vercel.app`, `2/2` UI tests `DiscoverFlowTests/testAtelier` + `RadarFlowTests/testPublishedDiscoverCompletesWithoutSampleFallback`).
- **Watchdog (`paddock-watchdog.yml`)**: Run `49746994152` — confirmed `events=7`, `etag_304=PASS`, `changes_feed=PASS`, `scheduler_freshness=stale` strictly due to the 5 `muse-*-cloud` sources awaiting `muse.ai` connection (`healthy_sources=2/7`).
- **Cron Silence Diagnosis**: GitHub Actions `schedule` crons did not trigger over a 7h window (`07:45Z -> 14:52Z`) despite `state=active`; solved by `$0` Cloudflare Worker Cron Orchestrator (`infra/cloudflare-radar-cron/`).

---

## 5. Remaining Actions & 72h / 168h Acceptance Gate

1. **Deploy Wave 1 Upgrades**: Merge/verify Wave 1 backend + iOS + CF Worker Cron (`paddock-radar-cron` with `GH_DISPATCH_TOKEN`), withdraw the 2 pre-`9b70618` leaked events via `POST /v1/admin/events/{id}/withdraw`.
2. **User 1-Step `muse.ai` Activation**: Drop `backend/scripts/muse_cloud_direct_bundle.py` (v3) into `/workspace/paddock/` + set `PADDOCK_MUSE_TOKEN` from `C:\Users\liuj\.paddock-secrets\muse_cloud_token.txt` (see [`docs/backend/MUSE_CLOUD_DIRECT_PACK.md`](MUSE_CLOUD_DIRECT_PACK.md)).
3. **72h Gate -> 168h Soak**:
   - `verify_live_pipeline.py --probe-prod` exits **`0`** (`healthy_sources == enabled_sources`, `degraded_sources == 0`, `events >= 1`).
   - `>= 98%` scheduled run continuity across 72h / 168h with zero manual interventions.
   - Real revisions (`booking_status`, dates, cancellations) observed end-to-end on iOS with `0` active booking buttons on cancelled events and `>= 95%` live precision.
