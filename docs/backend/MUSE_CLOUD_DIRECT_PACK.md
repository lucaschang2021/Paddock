# Muse v3 Autonomous Multi-Platform Direct Integration Pack

**Target Endpoint:** `https://paddock-api.vercel.app`  
**Runtime Requirement:** Python `3.12+` standard library **only** (`0` pip packages).  
**Drop-in File:** [`backend/scripts/muse_cloud_direct_bundle.py`](../../backend/scripts/muse_cloud_direct_bundle.py)

---

## 1. Install into `muse.ai` Workspace (`/workspace/paddock/`)

Copy the single file `muse_cloud_direct_bundle.py` into `/workspace/paddock/muse_cloud_direct_bundle.py`.  
v3 bundles five autonomous capabilities in one standalone Python 3.12 file:
1. **Strict 5-Channel URL Guard**: Validates `official`, `instagram`, `xiaohongshu`, `douyin`, `threads` — blocking WeChat (`mp.weixin.qq.com`), shortlinks (`xhslink.com`, `v.douyin.com`, `instagr.am`), tracking params (`?igsh=`, `?xsec_token=`), and redirects.
2. **Zero-Fabrication Translator (`translate_paddock_event_v1`)**: Preserves `date_unknown` and missing fields as `None`, mapping `event_name`, `category`, `organizer`, `country`/`city`, `venue`, `start`/`end`, `time_zone`, `drivers`, `booking_url`, `booking_status`, `source_url`, `published_at`, `last_verified_at`.
3. **Persistent SQLite Adaptive Account Scheduler (`source_schedule`)**:
   - **FAST (`5–15 min`)**: Imminent bookings (`300s`), race-weekend host boosts (`600s`), high-yield accounts (`900s`).
   - **NORMAL (`30–60 min`)**: Standard active accounts.
   - **SLOW (`6–24h`)**: Quiet accounts after `>=3` consecutive empty scans.
   - **HTTP 429 / Platform Block**: Immediate stop + exponential backoff (`backoff_until_epoch`).
4. **Continuous Change-Tracking Diff Engine (`known_events`)**: `client.track_and_enqueue(packet)` diffs tracked fields, emits revisions **only** on meaningful change (preserving `external_key` -> zero duplicates), and skips unchanged no-ops.
5. **Honest Acquisition Telemetry (`emit_acquisition_result`)**: Separates healthy zero-result (`status="not_modified"`) from real scraping failures (`status="failed"`, `error_code` in `platform_blocked`, `auth_required`, `rate_limited_429`, `browser_timeout`) so `/v1/scheduler/health` flips `degraded` immediately instead of hiding broken acquisition.

---

## 2. Configure Environment Secrets (`muse.ai` Secret Connector)

Never hardcode or commit tokens:

```bash
export PADDOCK_API_BASE_URL="https://paddock-api.vercel.app"
export PADDOCK_MUSE_TOKEN="<minted-multi-source-token-for-all-5-muse-channels>"
export PADDOCK_MUSE_SOURCE_ID="muse-instagram-cloud"
export PADDOCK_MUSE_STATE_DB="$HOME/.paddock-muse/state.db"
```

> **Token Scope**: Must authorize `["muse-official-cloud", "muse-instagram-cloud", "muse-xiaohongshu-cloud", "muse-douyin-cloud", "muse-threads-cloud"]` with `["observations:write", "runs:write", "receipts:read"]`.

---

## 3. Wire into `muse.ai` Cloud Computer / Cloud Browser Scheduled Hooks

```python
from muse_cloud_direct_bundle import MuseCloudClient, MuseCloudConfig, MuseCloudClientError

client = MuseCloudClient(MuseCloudConfig.from_env())
store = client.state_store

# 1. Register / pull due accounts for a platform (e.g. instagram, xiaohongshu, douyin, threads, official)
due = store.list_due_accounts(platform="instagram", limit=20)
for acct in due:
    try:
        packets = run_muse_cloud_browser_scan(acct["platform"], acct["handle"])  # your Muse collector
        new_cnt = 0
        for pkt in packets:
            try:
                res = client.track_and_enqueue(pkt)  # skips unchanged, queues new/revised
                if res["action"] in {"created", "revised"}:
                    new_cnt += 1
            except MuseCloudClientError as exc:
                print(f"Skipped invalid packet ({exc.code}): {exc.message}")

        store.record_account_outcome(acct["account_key"], status="ok", new_events_count=new_cnt)
    except RateLimit429Error as exc:
        store.record_account_outcome(
            acct["account_key"], status="failed", error_code="rate_limited_429",
            retry_after_seconds=exc.retry_after,
        )
        client.emit_acquisition_result(
            platform=acct["platform"], status="failed", error_code="rate_limited_429"
        )
    except PlatformBlockedError:
        store.record_account_outcome(
            acct["account_key"], status="failed", error_code="platform_blocked"
        )
        client.emit_acquisition_result(
            platform=acct["platform"], status="failed", error_code="platform_blocked"
        )

# 2. Drain outbox & emit per-platform heartbeat (or `not_modified` on healthy 0-new-event runs)
summary = client.drain_outbox()
print("Paddock sync:", summary["delivered"], summary["retried"], summary["heartbeat_receipt"])
```

CLI shortcuts:
```bash
python /workspace/paddock/muse_cloud_direct_bundle.py --enqueue-file /workspace/paddock/pending.json --track --drain
python /workspace/paddock/muse_cloud_direct_bundle.py --platform xiaohongshu --heartbeat-only
python /workspace/paddock/muse_cloud_direct_bundle.py --platform douyin --report-error platform_blocked
```

---

## 4. Verify Live Delivery & Troubleshooting

1. Read-only prod probe (exits `0` once all 5 Muse channels + open-web are healthy and `events >= 1`):
   ```bash
   python backend/scripts/verify_live_pipeline.py --probe-prod
   ```
2. Common codes: `401` check `PADDOCK_MUSE_TOKEN`; `403` token lacks that channel's `source_id`; `422` strip `?igsh=`/`?xsec_token=` & resolve shortlinks before `track_and_enqueue()`.
