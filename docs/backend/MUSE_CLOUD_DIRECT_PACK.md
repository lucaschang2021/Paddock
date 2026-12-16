# Muse Cloud -> Paddock v1.2 Direct Integration Pack

**Target Endpoint:** `https://paddock-api.vercel.app`  
**Runtime Requirement:** Python `3.12+` standard library **only** (`0` pip packages).  
**Drop-in File:** [`backend/scripts/muse_cloud_direct_bundle.py`](../../backend/scripts/muse_cloud_direct_bundle.py)

---

## 1. Install into `muse.ai` Workspace (`/workspace/paddock/`)

Copy the single file `muse_cloud_direct_bundle.py` into `/workspace/paddock/muse_cloud_direct_bundle.py`.  
It bundles:
- Strict 4-platform social URL validation (`instagram`, `xiaohongshu`, `douyin`, `threads`), blocking WeChat (`mp.weixin.qq.com`), shortlinks (`xhslink.com`, `v.douyin.com`, `instagr.am`), tracking params (`?igsh=`, `?xsec_token=`), and redirects.
- `translate_paddock_event_v1()` mapping Muse's `paddock-event/1` packets directly to Paddock `POST /v1/observations` (preserving `date_unknown` without date fabrication).
- Durable SQLite outbox (`$HOME/.paddock-muse/state.db`), `429`/`5xx` exponential backoff, dead-lettering after 5 permanent `4xx` errors, and `POST /v1/producer-runs` heartbeats.

---

## 2. Configure Environment Secrets (in `muse.ai` Secret Connector)

Never hardcode or commit tokens. Set these environment variables in Muse Cloud:

```bash
export PADDOCK_API_BASE_URL="https://paddock-api.vercel.app"
export PADDOCK_MUSE_TOKEN="<minted-multi-source-or-per-source-bearer-token>"
export PADDOCK_MUSE_SOURCE_ID="muse-instagram-cloud"   # default heartbeat source_id
export PADDOCK_MUSE_STATE_DB="$HOME/.paddock-muse/state.db"
```

> **Token Scope**: Mint via `POST /v1/admin/tokens` (or `mint_producer_token.py`) scoped to `["muse-official-cloud", "muse-instagram-cloud", "muse-xiaohongshu-cloud", "muse-douyin-cloud", "muse-threads-cloud"]` with `["observations:write", "runs:write", "receipts:read"]`.

---

## 3. Wire into Muse Cloud Scheduled Hook (10-Line Integration)

In your scheduled collector hook (replacing the old `trycloudflare.com` tunnel drop):

```python
from muse_cloud_direct_bundle import MuseCloudClient, MuseCloudConfig, MuseCloudClientError

client = MuseCloudClient(MuseCloudConfig.from_env())
for packet in new_or_updated_paddock_event_packets:  # [] on 0-event scans
    try:
        client.enqueue_paddock_event_v1(packet)
    except MuseCloudClientError as exc:
        print(f"Skipped invalid packet ({exc.code}): {exc.message}")

summary = client.drain_outbox()  # pushes observations + emits POST /v1/producer-runs heartbeat
print("Paddock sync:", summary["delivered"], summary["retried"], summary["heartbeat_receipt"])
```

Or via CLI:
```bash
python /workspace/paddock/muse_cloud_direct_bundle.py --enqueue-file /workspace/paddock/pending.json --drain
python /workspace/paddock/muse_cloud_direct_bundle.py --heartbeat-only   # on 0-new-event scans
```

---

## 4. Verify Live Delivery & Troubleshooting

1. **Read-only end-to-end check** (must exit `0`):
   ```bash
   python backend/scripts/verify_live_pipeline.py --probe-prod
   ```
2. **Error Codes**:
   - `401 token_revoked` / `missing_token`: check `PADDOCK_MUSE_TOKEN` in Muse Cloud secrets.
   - `403 forbidden_source`: token lacks `source_id` scope (`muse-official-cloud` vs `muse-*-cloud`).
   - `409 idempotency_conflict`: same `Idempotency-Key` reused with mutated body (never mutate packet without bumping hash).
   - `422 disallowed_host` / `query_disallowed`: strip `?igsh=` / `?xsec_token=` and resolve shortlinks before enqueuing; 5x permanent `4xx` moves the row to `status='dead_letter'` so it never blocks healthy items.
