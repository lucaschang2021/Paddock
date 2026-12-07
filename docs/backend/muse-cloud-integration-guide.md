# Muse Cloud → Paddock Event Radar Integration Guide (Sprint 003.1)

**2026-12-07 · Agent B (`@ig-multimodal-lead`) · Paddock Sprint 003.1**

This guide documents the production-ready HTTPS integration contract between **Muse Cloud** (Python 3.12.3 scheduled agent with persistent `$HOME` + SQLite) and **Paddock Event Radar** (`v1.2` deployed on `$0` Vercel Hobby + Neon PostgreSQL).

---

## 1. Architecture & Zero-Cost Infrastructure Summary

- **Live `$0` HTTPS Receiver (Deployed & Verified 2026-12-07)**:
  - **Base URL**: `https://paddock-api.vercel.app` (Vercel Hobby project `paddock-api`, region `iad1`, branch `feat/sprint-003.1-muse-integration`, deployment SSO protection disabled for direct Muse Cloud & iOS HTTPS access).
  - **Health Probes**: `GET https://paddock-api.vercel.app/health/live` (`200 OK`, `version: 1.2.0`), `GET https://paddock-api.vercel.app/health/ready` (`200 OK`, `database: ok`, `migration_head: 0003_producer_tokens`).
  - **Zero-Cost Reuse**: Reuses FlowTracer's existing Neon Free PostgreSQL store (`us-east-1`, same region as `iad1`) strictly isolated to the `paddock` schema (`version_table_schema="paddock"`). Verified zero regression on `https://flowtracer-beta.vercel.app/api/v1/health/ready` (`200 OK`).
- **Paddock HTTPS Receiver (`$0` Vercel Hobby + Neon PostgreSQL)**:
  - Stateless FastAPI ASGI service (`backend/vercel_entry.py` wrapping `paddock_service.main:create_app()`).
  - Isolated `paddock` PostgreSQL schema (`alembic` `version_table_schema="paddock"`), zero interference with FlowTracer.
  - **Free-Tier Boundaries**:
    - Vercel Hobby: `10s–60s` function timeout (Fluid Compute up to `300s`), `250 MB` unzipped bundle, `1–3s` cold start, `100 GB`/mo bandwidth.
    - Neon Serverless Free: `0.5 GiB` storage, compute auto-suspends after `5 min` idle (`1–3s` wake-up latency).
    - Because Muse Cloud executes its scheduled Instagram collection on Muse's persistent runtime + SQLite, Paddock requires **zero paid 24/7 VPS worker**.

### Live Closed-Loop Verification Summary (`MuseCloudClient -> https://paddock-api.vercel.app -> Neon -> Event API`)

| Verification Case | Live Result (`https://paddock-api.vercel.app`) |
| --- | --- |
| New F1 non-race activity (`POST /v1/observations`) | `HTTP 202`, `state: "applied"`, canonical `event_id` created (`revision = 1`, `team = null`) |
| Client SQLite dedup + Server identical retry | Client skipped unchanged locally; raw retry with identical `Idempotency-Key` + body returned `HTTP 202` with same `observation_id` & `event_id` (`0` duplicates) |
| Idempotency conflict (same key, mutated body) | `HTTP 409` rejected cleanly |
| Activity revision (`booking_status: open -> sold_out`) | `HTTP 202`, `revision = 2`, `lifecycle = "scheduled"` separated from `booking_status = "sold_out"`, `booking_sold_out` emitted in `GET /v1/notifications`, `GET /v1/ios/drop-events?preserve_null_team=true` preserved `team: null` |
| Zero-new-event run heartbeat (`POST /v1/producer-runs`) | `HTTP 202` (`status: "not_modified"`, `new_events_count: 0`), idempotent retry `HTTP 202`, `GET /v1/producer-runs/{run_id}` `200 OK`, visible in `GET /v1/scheduler/health` (`status: "healthy"`), `0` fake Observations / Event Revisions created |
| Cross-source permission isolation | Wrong-source write `HTTP 403`; cross-source observation & run receipt lookup `HTTP 404` |
| Live token revocation | Probe token returned `HTTP 200` before revoke and `HTTP 401` immediately after `revoke_producer_token`; primary `muse-cloud-s31-live` token remained `HTTP 200` |
| Post-probe hygiene | Synthetic smoke event cleaned up with immutability triggers re-enabled; `GET /v1/events` clean (`[]`), `GET /v1/sources` shows `muse-instagram-cloud` active |

---

## 2. Authentication & Revocable Token Lifecycle

Muse Cloud authenticates using a **source-scoped, revocable Bearer token** injected via Muse's custom connector secret environment (`PADDOCK_MUSE_TOKEN`):

- **Provisioning / Minting (Out-of-Band CLI)**:
  ```powershell
  python backend/scripts/mint_producer_token.py `
    --register-muse `
    --label "muse-cloud-prod-2026-12" `
    --output-credentials "C:\secure\outside-repo\muse-creds.json"
  ```
- **Source Scope**: `muse-instagram-cloud` (`source_type="api"`, `recommended_mode="official_json_api"`, `tier=5`, `allowed_hosts=["www.instagram.com", "instagram.com"]`).
- **Token Security**:
  - Only `SHA-256(token)` is stored in `paddock.producer_token`.
  - Plaintext tokens are **never** committed to Git or logged by the API.
  - Instant revocation without disabling the source: `mint_producer_token.py --revoke <token_id_or_sha> --revoke-reason "rotated"` -> future requests return `401 token_revoked`.

---

## 3. Muse Cloud Client (`muse_cloud_client.py`, Python 3.12.3 Stdlib-Only)

Copy or import [`backend/acquirers/instagram/muse_cloud_client.py`](../../backend/acquirers/instagram/muse_cloud_client.py) directly on Muse Cloud (zero third-party pip packages required).

### Environment Variables
| Variable | Required | Example / Default |
| --- | :---: | --- |
| `PADDOCK_API_BASE_URL` | Yes | `https://paddock-api.vercel.app` |
| `PADDOCK_MUSE_TOKEN` | Yes | `pdk_live_muse_instagram_c_...` (via Muse secret connector) |
| `PADDOCK_MUSE_SOURCE_ID` | No | `muse-instagram-cloud` (default) |
| `PADDOCK_MUSE_STATE_DB` | No | `$HOME/.paddock-muse/state.db` (default) |

### Idempotency-Key Recipes
- **Observation (`POST /v1/observations`)**:
  ```python
  idempotency_key = f"muse-{source_id}-{post_id}-{body_sha256[:16]}"[:128]
  ```
  - Exact retry / duplicate post -> identical `body_sha256` and `Idempotency-Key` -> API replays `202` with original `observation_id` & `event_id` (zero duplicates).
  - Updated caption / booking status / date -> new `body_sha256` -> new `Idempotency-Key` with the **same `external_key`** (`ig-{handle}-{post_id}`) -> API advances `revision + 1` and emits an `event_notification`!
- **Run Heartbeat (`POST /v1/producer-runs`)**:
  ```python
  idempotency_key = f"muse-run-{run_id}"[:128]
  ```

---

## 4. Exact Endpoint Payloads & Examples

### Case 1: New Non-Race F1 Activity (`POST /v1/observations`)
```bash
curl -X POST "https://<paddock-host>/v1/observations" \
  -H "Authorization: Bearer $PADDOCK_MUSE_TOKEN" \
  -H "Idempotency-Key: muse-muse-instagram-cloud-3501002-9f8e7d6c5b4a3210" \
  -H "Content-Type: application/json" \
  -d '{
    "source_id": "muse-instagram-cloud",
    "external_key": "ig-tagheuer-3501002",
    "source_url": "https://www.instagram.com/p/C_tag_london/",
    "observed_at": "2026-12-07T10:00:00Z",
    "body_sha256": "9f8e7d6c5b4a32109f8e7d6c5b4a32109f8e7d6c5b4a32109f8e7d6c5b4a3210",
    "extractor_version": "muse-cloud-v1",
    "facts": {
      "kind": "popup",
      "activity_category": "driver_appearance",
      "title": "TAG Heuer London F1 Driver Q&A Night",
      "organizer": "TAG Heuer",
      "team": null,
      "region": "London, UK",
      "venue": "TAG Heuer Oxford Street Boutique",
      "start_date": "2026-12-18",
      "end_date": "2026-12-18",
      "starts_at": "2026-12-18T18:30:00Z",
      "ends_at": "2026-12-18T20:30:00Z",
      "time_zone": "Europe/London",
      "booking_channel": "Universe Ticketing",
      "booking_url": "https://www.universe.com/events/tag-london-qa",
      "booking_status": "open",
      "drivers": ["Max Verstappen", "Kimi Antonelli"],
      "official_announcement_url": "https://www.instagram.com/p/C_tag_london/",
      "lifecycle": "scheduled"
    }
  }'
```

### Case 2: Booking Status / Date Change (`POST /v1/observations` -> `revision + 1`)
Keep `"external_key": "ig-tagheuer-3501002"`, compute the new `body_sha256`, use a new `Idempotency-Key`, and update `"booking_status": "sold_out"` (or `"reopened"`, or `"lifecycle": "postponed"`). Paddock atomically increments `revision` and emits a `booking_sold_out` / `booking_reopened` / `event_postponed` record on `GET /v1/notifications`.

### Case 3: 0-New-Event Run Heartbeat (`POST /v1/producer-runs`)
When a scheduled Muse Cloud scan finds **0 new or changed events**, do **NOT** call `POST /v1/observations`. Call `POST /v1/producer-runs`:
```bash
curl -X POST "https://<paddock-host>/v1/producer-runs" \
  -H "Authorization: Bearer $PADDOCK_MUSE_TOKEN" \
  -H "Idempotency-Key: muse-run-20261207-1000" \
  -H "Content-Type: application/json" \
  -d '{
    "source_id": "muse-instagram-cloud",
    "status": "not_modified",
    "started_at": "2026-12-07T10:00:00Z",
    "finished_at": "2026-12-07T10:00:03Z",
    "fetched_count": 40,
    "new_events_count": 0,
    "updated_events_count": 0,
    "unchanged_count": 40,
    "duration_ms": 2850,
    "checkpoint": {
      "run_id": "20261207-1000",
      "accounts_scanned": 9,
      "posts_scanned": 40,
      "cursors": {
        "tagheuer": {"last_post_id": "3501002", "last_published_at": "2026-12-07T10:00:00+00:00"}
      }
    }
  }'
```
This writes to `paddock.scheduler_run_log` and `paddock.source_schedule_state` so `GET /v1/scheduler/health` reflects live Muse Cloud liveness without creating fake `Observation` rows or bumping `event_revision`.

### Python 3.12.3 Usage Snippet
```python
from datetime import UTC, datetime
from acquirers.instagram.muse_cloud_client import (
    MuseCloudClient,
    MuseCloudConfig,
    MuseEventPayload,
)

client = MuseCloudClient(MuseCloudConfig.from_env())
summary = client.sync_cycle(
    accounts_scanned=9,
    posts_scanned=40,
    candidate_events=[
        # Pass MuseEventPayload(...) objects for new/changed events; [] for 0-event run
    ],
)
print(summary.run_status, summary.new_events_count, summary.heartbeat_receipt)
```

---

## 5. Error & Retry Semantics

| HTTP Status | Meaning | Client Action | SQLite Cursor |
| :---: | --- | --- | --- |
| `200` / `202` | Accepted / replayed | Success | **Committed** |
| `429` / `5xx` / Timeout | Rate limit / Neon cold wake / transient outage | Exponential backoff + jitter, **same `Idempotency-Key`** | **Unchanged** |
| `401` | Missing, expired, or revoked token | Fail fast (`NonRetryableDeliveryError`) | **Unchanged** |
| `403` | Token lacks `source_id` or scope | Fail fast (`NonRetryableDeliveryError`) | **Unchanged** |
| `409` | `Idempotency-Key` reused with different body | Fail fast (`NonRetryableDeliveryError`) | **Unchanged** |
| `422` | Schema / non-HTTPS URL / disallowed host | Fail fast (`NonRetryableDeliveryError`) | **Unchanged** |
