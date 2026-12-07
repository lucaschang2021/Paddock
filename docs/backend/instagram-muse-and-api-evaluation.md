# WP-2: Instagram Intelligence Integration, Muse Evaluation & Graph API Assessment

**2026-12-07 · Agent B (`@ig-multimodal-lead`) · Paddock Sprint 003 (WP-2)**

This document specifies Paddock's three independent Instagram acquisition adapters (`backend/acquirers/instagram/`), evaluates **Muse** vs **Meta Graph API `business_discovery`** vs **Standalone Connector** empirically and honestly, and documents the **High-Signal Non-Team Account Registry**.

---

## 1. Three Independent Adapter Architecture (`InstagramSourceAdapter`)

All adapters implement the `InstagramSourceAdapter` protocol in [`backend/acquirers/instagram/base.py`](../../backend/acquirers/instagram/base.py), emitting normalized `InstagramPost` records (`post_id`, `account_handle`, `account_tier`, `caption`, `media_type`, `media_urls`, `permalink`, `published_at`, `location_name`, `raw_sha256`, `adapter_kind`, `checkpoint_cursor`) and persisting incremental `InstagramCheckpoint` cursors (`last_post_id` + `last_published_at` + bounded boundary `seen_post_ids`) for zero duplicate emission.

The three adapters share zero cross-imports and fail closed independently:

| Adapter | Module | `adapter_kind` | Transport | Startup & Compliance Guard |
| --- | --- | --- | --- | --- |
| `MuseInstagramAdapter` | [`muse_adapter.py`](../../backend/acquirers/instagram/muse_adapter.py) | `"muse"` | `MUSE_EXPORT_DIR` (`.json`/`.ndjson`) or `MUSE_API_URL` (HTTPS / loopback HTTP) | Fails closed (`ready=False`) when both `MUSE_EXPORT_DIR` and `MUSE_API_URL` are unset |
| `InstagramBusinessDiscoveryAdapter` | [`business_discovery_adapter.py`](../../backend/acquirers/instagram/business_discovery_adapter.py) | `"business_discovery"` | Meta Graph API v21.0 (`GET https://graph.facebook.com/v21.0/{ig_user_id}`) | Fails closed on missing `IG_BUSINESS_USER_ID` / `IG_ACCESS_TOKEN` or `IG_ACCOUNT_TYPE=personal`; tracks `X-App-Usage` & `X-Business-Use-Case-Usage` (200 req/user/hr) |
| `InstagramConnectorAdapter` | [`connector_adapter.py`](../../backend/acquirers/instagram/connector_adapter.py) | `"connector"` | Authorized webhook (`X-Hub-Signature-256` HMAC-SHA256) or `IG_CONNECTOR_FEED_URL` / `IG_CONNECTOR_FEED_DIR` | Fails closed if unconfigured or webhook signature invalid |

---

## 2. Honest Evaluation of Muse Capabilities & Empirical Host Gap Check

### 2.1 Verified Sprint 003 Benchmark Evidence
In Sprint 003's benchmark evaluation of Muse output on F1 ecosystem accounts:
- **Coverage & Reliability**: **9 accounts**, **339 posts**, **0 errors** across the captured window.
- **Event Recall**: **4/5 known events hit** (`80%` baseline recall prior to multi-line Web/RSS corroboration), confirming high value for sponsor pop-ups, boutique driver meet-and-greets, and venue watch parties that publish poster-first announcements on Instagram before appearing on official websites.

### 2.2 Empirical Headless / CLI / Cron Availability Check (This Host)
To avoid claiming unverified automation capabilities, we probed this workstation directly during Sprint 003 implementation:
- `Get-Command muse` on Windows PowerShell returned **no executable** on `PATH`.
- `D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe` (`importlib.metadata`) contains **no `muse` Python package**.
- No Muse MCP server or plugin is registered in the workspace environment.

**Honest Operational Conclusion**:
1. **Unverified**: Unattended local headless execution of Muse via a standalone CLI binary or OS `cron` job is **not** available/verified on this host — Muse output in this environment originates from an interactive session or an external Muse service/export pipeline.
2. **Production Integration Pattern**: `MuseInstagramAdapter` bridges this boundary cleanly without fragile UI automation or login-wall scraping:
   - Whenever an interactive Muse session or external collector writes JSON/NDJSON exports to `MUSE_EXPORT_DIR` (or serves an authorized bridge at `MUSE_API_URL`), Paddock's continuous scheduler ingests those posts incrementally on schedule with strict `last_post_id` + `last_published_at` checkpointing and zero duplicates.
   - If neither `MUSE_EXPORT_DIR` nor `MUSE_API_URL` is provisioned, `MuseInstagramAdapter.startup_check()` returns `ready=False` honestly rather than falling back to unauthorized scraping.

---

## 3. Meta Graph API `business_discovery` & Permission Boundaries

`InstagramBusinessDiscoveryAdapter` implements the official Graph API v21.0 endpoint:

```text
GET https://graph.facebook.com/v21.0/{ig_user_id}?fields=business_discovery.username({target}){id,username,media.limit({limit}).after({cursor}){id,caption,media_type,media_url,permalink,timestamp,children{media_type,media_url}}}
```

### Strict Permission & Rate-Limit Rules
1. **Personal Instagram Accounts DO NOT Grant `business_discovery` Access**:
   - Calling `business_discovery` requires an **Instagram Professional / Business account** linked to a **Facebook Page** with an OAuth token holding `instagram_basic` and `pages_show_list` (or Meta App Review equivalent).
   - A personal Instagram login or personal consumer account **cannot** invoke `business_discovery`, and `business_discovery` **cannot** query personal target accounts (Meta returns Graph error `#803` / subcode `2207013`).
   - `InstagramBusinessDiscoveryAdapter.startup_check()` explicitly blocks `account_type="personal"` with `PermissionBoundaryError`.
2. **Rate-Limit Awareness (200 req/user/hour cap)**:
   - Every response inspects `X-App-Usage` and `X-Business-Use-Case-Usage` JSON headers (`call_count`, `total_cputime`, `total_time`, `estimated_time_to_regain_access`).
   - Usage `>= 85%` emits a soft backoff warning (`retry_after_seconds=60.0`); usage `>= 98%`, HTTP `429`, or Graph codes `4`/`17`/`32`/`613` raise `RateLimitBackoffError` with computed `retry_after_seconds` so `paddock_service/scheduler.py` backs off gracefully without burning quota.
3. **Incremental Early-Stop Pagination**:
   - Walks `media.paging.cursors.after` up to `max_pages` and stops immediately once page timestamps reach `<= checkpoint.last_published_at`.

---

## 4. High-Signal Non-Team Account Registry (`account_registry.py`)

**Key Empirical Insight**: Official F1 team accounts (`@mclaren`, `@williamsracing`, `@mercedesamgf1`) are **NOT** the primary source of non-race fan events — their feeds are dominated by race-weekend telemetry, qualifying recaps, and PR graphics. The highest event density for pop-up stores, driver appearances, simulator nights, and brand collabs comes from **sponsors**, **regional brand accounts**, **venues/circuits**, and **independent organizers**.

[`account_registry.py`](../../backend/acquirers/instagram/account_registry.py) encodes this in `CURATED_INSTAGRAM_ACCOUNTS`:
- **Sponsors (`priority` 84–94, 12 curated accounts)**: `tagheuer`, `heineken`, `pirelli`, `lego`, `puma`, `adidas`, `hilton`, `kitkat`, `hotwheelsofficial`, `louisvuitton`, `peroni`, `tommyhilfiger`.
- **Regional Brand Accounts (`priority` 83–95)**: `pumamotorsport`, `adidaslondon`, `pumajapan`, `abudhabievents`.
- **Venues & Circuits (`priority` 89–97, 8 curated venues)**: `f1arcade` (UK), `f1arcadeusa` (US), `f1exhibition`, `ymcofficial` (Yas Marina), `silverstonemuseum`, `f1nightrace` (Marina Bay), `f1lasvegas` (Las Vegas GP Plaza), `cota_official` (COTA).
- **Independent Organizers & Museums (`priority` 84–90)**: `f1experiences`, `petersenmuseum`, `goodwoodrrc`.
- **Official Team Accounts (`priority` 35–38, `AccountCategory.OFFICIAL_TEAM`)**: Retained only for low-frequency corroboration and excluded from `InstagramAccountRegistry.list_high_signal()`.

---

## 5. Compliance & Security Invariants

- **Strict Platform Exclusion**: `DISALLOWED_PLATFORM_DOMAINS` and `DISALLOWED_HANDLE_MARKERS` in `base.py` reject Xiaohongshu (`xiaohongshu.com`, `xhslink.com`) and WeChat Official Accounts (`mp.weixin.qq.com`, `weixin.qq.com`, `wechat.com`) across all adapters.
- **No Anti-Bot / Login-Wall Bypass**: Zero cookie-harvesting, CAPTCHA solving, or private-account scraping.
- **Zero Plaintext Secrets**: Credentials are read exclusively from environment variables (`MUSE_API_TOKEN`, `IG_BUSINESS_USER_ID`, `IG_ACCESS_TOKEN`, `IG_CONNECTOR_BEARER_TOKEN`, `IG_CONNECTOR_WEBHOOK_SECRET`).
