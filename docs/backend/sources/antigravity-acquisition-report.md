# F1 Global Event Radar — Source Registry & Multi-Source Live Acquisition Report

**2026-12-01 · Agent B (`@f1-acquirer`) · Paddock Sprint 001**

This report documents the 5-tier F1 Global Event Radar source registry ([`source-registry.json`](source-registry.json)), preflight `robots.txt` governance checks, six live multi-source acquisition experiments processed through FlowTracer's real static Scrapling 0.4.15 extractor (`app.adapters.acquisition.static_scrapling.observe_html`), structured capture receipts ([`antigravity-f1-captures.json`](antigravity-f1-captures.json)), and the offline deterministic replay verifier ([`verify_flowtracer_f1_acquisitions.py`](verify_flowtracer_f1_acquisitions.py)). It complements the baseline single-row capture in [`README.md`](README.md) and [`fia-2026-abu-dhabi.json`](fia-2026-abu-dhabi.json).

All recurring collection remains **disabled** (`enabled: false`) in Sprint 001, FlowTracer's product browser route remains **fail-closed** (`BROWSER_DYNAMIC_ENABLED = False`), and the iOS 26 SwiftUI app continues to render its four bundled `MockFlowTracerClient` samples independently of live network ingestion.

---

## 1. Curated 5-Tier F1 Global Event Radar Source Registry

The registry in [`source-registry.json`](source-registry.json) enrolls **12 curated first-party and open structured sources** across five authority tiers. Every source sets `flowtracer_source_family = "event"` and `enabled = false` for Sprint 001.

| Tier | `source_id` | Publisher | Event Kinds | `source_type` | Recommended Mode | `discovery_mode` | Poll (min) | External Key Rule & Authority Scope |
| :---: | --- | --- | --- | :---: | --- | :---: | ---: | --- |
| **1** | `fia-f1-calendar` | FIA | `race_weekend` | `url` | `native_static` | `same_path` | 720 | `f1-{season}-{meeting_slug}` — Governing-body homologated round dates, venue assignments, and WMSC calendar amendments (`Crawl-delay: 10`). |
| **2** | `formula1-race-page` | Formula 1 | `race_weekend` | `url` | `native_static` | `same_path` | 360 | `f1-{season}-{race_slug}` -> `f1-{season}-{meeting_slug}` — Promoter race schedule, sponsored Grand Prix titles, round order, and completed/upcoming status. |
| **2** | `jolpica-f1-calendar-api` | Jolpica-F1 (Ergast JSON API) | `race_weekend` | `api` | `official_json_api` | `single_page` | 360 | `jolpica-f1-{season}-r{round}-{circuit_id}` — Supporting structured UTC session instants (FP1..Race) and WGS84 circuit coordinates; subordinate to FIA/F1 on date disputes. |
| **3** | `yas-marina-events` | Yas Marina Circuit (Ethara) | `race_weekend`, `popup`, `other` | `url` | `wp3_dynamic_candidate` | `same_path` | 1440 | `ymc-{season}-{event_slug}` — Circuit-hosted Abu Dhabi GP fan zones, Yasalam concert access, and pit-lane walk windows. |
| **3** | `monza-circuit-events` | Autodromo Nazionale Monza | `race_weekend`, `popup`, `watch_party` | `url` | `wp3_dynamic_candidate` | `same_domain` | 720 | `monza-{season}-{event_slug}` — Monza circuit calendar, Italian GP local promoter notices, and Fan Village / Tifosi park activations (prefer `.ics` export before WP-3). |
| **3** | `shanghai-f1-juss` | Juss Sports / Shanghai Int'l Circuit | `race_weekend`, `popup` | `url` | `wp3_dynamic_candidate` | `same_domain` | 720 | `juss-f1china-{season}-{event_slug}` — Chinese GP promoter ticketing windows, Checkered Flag Music Carnival, and Shanghai city fan festivals. |
| **4** | `mercedes-team-events` | Mercedes-AMG PETRONAS F1 Team | `popup`, `merch_drop` | `url` | `native_static` | `approved_domains` | 360 | `mercedes-{season}-{category}-{slug}` — First-party Silver Arrows popups and official championship/teamwear merch drops (`www.mercedesamgf1.com`, `shop.mercedesamgf1.com`). |
| **4** | `ferrari-scuderia-events` | Scuderia Ferrari HP | `popup`, `merch_drop`, `watch_party` | `url` | `wp3_dynamic_candidate` | `same_path` | 720 | `ferrari-{season}-{category}-{slug}` — First-party Scuderia Ferrari Tifosi villages, Rosso Corsa popups, and Monza/Miami capsule drops. |
| **4** | `mclaren-racing-events` | McLaren Racing | `popup`, `merch_drop` | `url` | `native_static` | `same_path` | 720 | `mclaren-{season}-{category}-{slug}` — First-party Papaya fan activations, partner café popups, and limited merch releases. |
| **4** | `redbull-racing-events` | Oracle Red Bull Racing | `popup`, `merch_drop` | `url` | `wp3_dynamic_candidate` | `same_path` | 720 | `redbull-{season}-{category}-{slug}` — First-party showruns, fan activations, and seasonal livery/capsule drops. |
| **5** | `f1-arcade-uk` | Kindred Concepts (F1 Arcade UK/US) | `watch_party` | `url` | `wp3_dynamic_candidate` | `same_domain` | 720 | `f1arcade-{country}-{venue_slug}-{season}-{meeting_slug}` — Venue-scoped watch-party screenings (London, Birmingham, US venues) and starting ticket offers. |
| **5** | `f1-experiences` | QuintEvents / F1 Experiences | `other`, `popup` | `url` | `native_static` | `same_domain` | 1440 | `f1exp-{season}-{meeting_slug}-{package_slug}` — Operator-scoped hospitality packages and package pricing; never overrides FIA/F1 race dates. |

---

## 2. `robots.txt` Preflight Governance Audit

Per strict Sprint 001 governance, every live target host was checked at `/robots.txt` (`User-Agent: Paddock-Sprint-001-research/1.0`, `httpx==0.28.1` on Python `3.13.7`) before issuing any content request. No CAPTCHA, Cloudflare Turnstile, login wall, TLS spoof, or `Disallow` path was bypassed.

| Host Key | `robots.txt` URL | Retrieved At (UTC) | HTTP Status | Bytes | SHA-256 (prefix) | Crawl-Delay | Ruling for Target Path |
| --- | --- | --- | :---: | ---: | --- | :---: | --- |
| `fia` | `https://www.fia.com/robots.txt` | `2026-12-01T06:30:18Z` | `200` | 2,270 | `bdc7781259daf6e7...` | **10 s** | **Allowed** (`/news/*` permitted; waited >160 s before issuing single GET). |
| `formula1` | `https://www.formula1.com/robots.txt` | `2026-12-01T06:30:19Z` | `200` | 97 | `05ed0aafa11f3b1f...` | 0 s | **Allowed** (`Allow: /`; only `/en/latest/tags/*` disallowed). |
| `jolpica` | `https://api.jolpi.ca/robots.txt` | `2026-12-01T06:30:19Z` | `200` | 2,676 | `3073d1e371afb327...` | 0 s | **Allowed** (`Allow: /`; `Content-Signal: search=yes,ai-train=no,use=reference`). |
| `f1arcade` | `https://f1arcade.com/robots.txt` | `2026-12-01T06:30:20Z` | **TLS Error** | 0 | `null` | — | **Stopped immediately** (`ConnectError: [SSL: UNEXPECTED_EOF_WHILE_READING] (_ssl.c:1032)`). Zero page requests sent. |
| `monza` | `https://www.monzanet.it/robots.txt` | `2026-12-01T06:30:25Z` | `404` | 9 | `0019dfc4b32d63c1...` | 0 s | **Allowed** (HTTP `404 Not Found` on `/robots.txt` is unrestricted per RFC 9309 §2.3.1.4). |
| `mercedes` | `https://www.mercedesamgf1.com/robots.txt` | `2026-12-01T06:30:27Z` | `200` | 134 | `8f9823185ee89af7...` | 0 s | **Allowed** (`User-agent: * Allow: /`). |

---

## 3. Multi-Source Live Acquisition & FlowTracer Scrapling 0.4.15 Metrics

All permitted targets were fetched with a single polite GET (`BypassSandbox: true` used strictly for the minimal `httpx` fetch step) and then analyzed completely **offline inside the sandbox** using `D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe` (`PYTHONPATH=D:\FlowTracer\backend`) via `app.adapters.acquisition.static_scrapling.observe_html(FetchResponse(...), SourceFamily.EVENT, "default")`.

### 3.1 Transport & `ExtractionObservation` Summary

| Capture ID | Tier | HTTP | Content-Type | Bytes | Body SHA-256 (prefix) | `meaningful_chars` | `visible_chars` | `navigation_chars` | Scripts | `quality_score` | `quality_bucket` | Extracted Title / Gate Outcome |
| --- | :---: | :---: | --- | ---: | --- | ---: | ---: | ---: | ---: | :---: | :---: | --- |
| `fia-2026-calendar` | 1 | `200` | `text/html; charset=utf-8` | 89,576 | `def19f7e91a9a151...` | 10,504 | 10,504 | 0 | 53 | **`0.9500`** | `acceptable` | `"FIA and Formula 1 announce 2026 calendar"` (`published_at=2025-06-09T17:13:00Z`, 128 links) |
| `formula1-2026-schedule` | 2 | `200` | `text/html; charset=utf-8` | 655,316 | `220dd0ca2582659c...` | 3,670 | 4,555 | 885 | 41 | **`0.7306`** | `acceptable` | `"F1 - The Official Home of Formula 1® Racing"` (95 links; all 23 active rounds in `<main>`) |
| `jolpica-2026-calendar` | 2 | `200` | `application/json` | 14,292 | `4cb49ba79da78562...` | — | — | — | — | **N/A (JSON)** | **Blocked in FT** | 23 JSON race objects; `select_candidates(SourceType.API)` -> `acquisition_no_backend` |
| `monza-home-en` | 3 | `200` | `text/html; charset=UTF-8` | 230,554 | `8b2f6663db278aef...` | 1,693 | 3,556 | 1,265 | 115 | **`0.8073`** | `acceptable`* | `"Autodromo Nazionale Monza \| The Temple of Speed"` (*widget shows `0 events found.`!) |
| `mercedes-home` | 4 | `200` | `text/html; charset=utf-8` | 818,785 | `0c773b748100253a...` | 400 | 1,275 | 862 | 22 | **`0.8265`** | `acceptable` | `"Official Mercedes-AMG PETRONAS F1 Team Website..."` (`ETag: W/"157f9hmdspxhjrn"`, slide 0 merch drop) |
| `f1arcade-robots-tls-block` | 5 | `null` | — | 0 | — | — | — | — | — | — | `blocked` | `ConnectError: [SSL: UNEXPECTED_EOF_WHILE_READING]` on `httpx` OpenSSL 3 |

### 3.2 Key Empirical Findings

1. **Whole-Body Hash Churn vs Byte-Identical Fragment Stability (`fia-f1-calendar`)**:
   - Comparing the baseline capture at `06:01:23Z` ([`fia-2026-abu-dhabi.json`](fia-2026-abu-dhabi.json), SHA-256 `169b5797...`) with our capture at `06:33:03Z` (`def19f7e...`), both responses are **exactly `89,576` bytes** and the Abu Dhabi table row at byte offset `71992` has the **exact same SHA-256** (`016b9416d2b7b15db54502aca504d38e03978d1e98f27327c4f45476e263055c`), while rotating Drupal/Cloudflare shell tokens altered the full-body hash.
   - **Design consequence**: Paddock's `POST /v1/observations` stores `body_sha256` for raw transport provenance, while entity resolution keys on `(source_id, external_key)` and compares normalized `facts` before incrementing `event.current_revision`.

2. **Real-World 2026 Calendar Amendment Across Tiers 1 & 2 (`24 rounds -> 23 rounds`)**:
   - FIA's June 9, 2025 announcement table lists **24 planned rounds** (including April Sakhir & Jeddah).
   - Live December 1, 2026 captures from both `formula1.com/en/racing/2026` and `api.jolpi.ca/ergast/f1/2026.json` reflect **23 active rounds**: Saudi Arabia is absent, Bahrain moved to Round 16 (`2026-10-02`..`2026-10-04`), Azerbaijan shifted to `2026-09-24`..`2026-09-26`, Round 2 China (`2026-03-13`..`2026-03-15`) and Round 13 Italy (`2026-09-04`..`2026-09-06`) carry `Chequered Flag` (`completed`), and **Round 23 Abu Dhabi (`2026-12-04`..`2026-12-06`, Yas Marina)** is marked `NEXT RACE` (`scheduled`).
   - This directly validates Paddock's stable `external_key` (`f1-2026-abu-dhabi` surviving round renumbering from R24 to R23) and append-only `event_revision` history.

3. **FlowTracer's Dual Block on `SourceType.API` / `application/json` (`jolpica-f1-calendar-api`)**:
   - Empirical verification against `D:\FlowTracer\backend` confirms two independent fail-closed gates:
     1. `app.services.acquisition_router.select_candidates(source_type=SourceType.API, mode=AcquisitionMode.AUTO, allow_browser=False)` immediately raises `CollectionError("acquisition_no_backend", "No acquisition backend is available for this source")` (`acquisition_router.py:117-120`).
     2. `DEFAULT_OPERATOR_SITE_POLICY.allowed_content_types` (`acquisition_policy.py:63-72`) allows only HTML, XML/RSS/Atom, and PDF — rejecting `application/json` with `site_policy_denied`.
   - **How Paddock handles JSON feeds**: Rather than weakening FlowTracer's frozen `router-v1` invariants in Sprint 001, structured JSON feeds (`api.jolpi.ca`, Shopify `/products/*.json`) are ingested either by an **external Paddock producer** authenticating directly to Paddock's `POST /v1/observations` with a source-scoped bearer token, or in a later FlowTracer phase via an explicitly admitted `BackendName.JSON_API` adapter with JSON schema size/depth preflight limits.

4. **Hydrated-Widget False-Positive `quality_score` & `.ics` Discovery (`monza-circuit-events`)**:
   - FlowTracer's `observe_html` scored `https://www.monzanet.it/en/` at **`0.8073` (`acceptable`)** because surrounding circuit prose supplied `1,693` `meaningful_chars` (saturating the 400-character threshold in `extraction_quality.py:39`).
   - However, Scrapling `Selector` inspection of the retained `tribe-events` widget fragment (`offset=96990`) reveals `<span class="tribe-events-view-loader__text...">0 events found.</span>` alongside `115` executable scripts, while the hero `<h2>` already promotes `Formula 1 Gran Premio d'Italia 2027`.
   - Crucially, static link extraction also uncovered Monza's subscribe dropdown URL: `https://www.monzanet.it/en/?post_type=tribe_events&ical=1&eventDisplay=list`. **Architectural lesson**: generic prose quality scores cannot prove an embedded event calendar hydrated; domain extractors must validate event-row selectors, and `.ics`/RSS discovery should always precede WP-3 browser escalation.

5. **SSR `aria-hidden` Carousel Filtering & Static Extractor Edge Case (`mercedes-team-events`)**:
   - `https://www.mercedesamgf1.com/` (`818,785` bytes, `ETag: W/"157f9hmdspxhjrn"`) scored **`0.8265` (`acceptable`)** with `meaningful_chars = 400` and `navigation_chars = 862` (`67.6%` nav noise).
   - Scrapling captured active merchandise slide `0` (`"2026 Constructors' World Championship T-shirt Black"` -> `shop.mercedesamgf1.com/products/2026-constructors-world-championship-t-shirt-black`), while slides `1..11` were excluded from `observe_html` text because React Slick renders inactive SSR slides with `aria-hidden="true"` (filtered by `static_scrapling._is_hidden` at line 161).
   - In addition, offline fixture testing identified a minor bug in `static_scrapling.py:391`: when a page lacks both `meta[property="og:title"]` and `<h1>`, the fallback `page.css("head title")` passes Scrapling `Selector` wrappers instead of raw `lxml` elements into `_first_value()`, causing `observe_html` to return `extraction_observation_failed`. All four live F1 HTML pages included `og:title` and were unaffected, but Paddock's FlowTracer backlog should switch line 391 to `root.cssselect("head title")`.

6. **Upstream TLS Fingerprint / WAF Refusal (`f1-arcade-uk`)**:
   - `https://f1arcade.com/robots.txt` terminated TLS handshake (`[SSL: UNEXPECTED_EOF_WHILE_READING]`) against Python `httpx==0.28.1` (OpenSSL 3), whereas system browsers/readers (noted in [`README.md`](README.md)) can read public watch-party listings (`GBP 39` London / `GBP 29` Birmingham for Dec 6). Because WAF/JA3 blocks occur at TLS negotiation and anti-bot circumvention is strictly prohibited, Tier 5 hospitality venues that block automated TLS clients must be onboarded via commercial partner feeds, `.ics` exports, or approved operator allowlisting — **never** stealth browser evasion.

---

## 4. Routing Architecture Conclusion: Static vs JSON API vs WP-3 Dynamic

| Acquisition Path | Admitted in Sprint 001? | Target F1 Sources | Empirical Justification & Guardrails |
| --- | :---: | --- | --- |
| **`native_static`** (`native_http` + Scrapling 0.4.15 `Selector`) | **Design-ready** (FlowTracer `router-v1` supported) | `fia-f1-calendar`, `formula1-race-page`, `mercedes-team-events` (articles/slide 0), `mclaren-racing-events`, `f1-experiences` | Proven `quality_score` `0.7306`–`0.9500` on live SSR/static HTML; pair with per-source Scrapling CSS/table assertions and `If-None-Match` / `If-Modified-Since` conditional GETs. |
| **`official_json_api` / `.ics` Feed** (External Paddock Producer) | **Design-ready via `POST /v1/observations`** (Blocked inside FlowTracer `router-v1`) | `jolpica-f1-calendar-api`, Monza `?ical=1` export, permitted Shopify product feeds | Avoids fragile HTML/JS scraping completely; supplies exact UTC instants and coordinates while respecting FlowTracer's frozen `SourceType.API` refusal until a dedicated JSON/iCal adapter is admitted. |
| **`wp3_dynamic_candidate`** (Isolated Browser Worker) | **Blocked (`BROWSER_DYNAMIC_ENABLED = False`)** | `yas-marina-events`, `shanghai-f1-juss`, `ferrari-scuderia-events`, `redbull-racing-events` (and `monza-circuit-events` only if `.ics` is insufficient) | Hold strictly behind FlowTracer WP-3 R3 (interception/worker WSS policy), R4 (PID/memory caps), and R5 (dedicated queue isolation) closure on a 2-vCPU / 4-GiB Linux VPS pilot. Never use WP-3 to bypass anti-bot/TLS blocks (`f1-arcade-uk`). |

---

## 5. Offline Reproduction Commands

Both verifiers run **100% offline** inside the standard sandbox with zero network calls using the FlowTracer worktree Python 3.13.7 virtual environment (`scrapling==0.4.15`):

```powershell
# 1. Verify 12-source registry, FlowTracer router/quality gates, robots preflight records,
#    14 retained HTML/JSON fragment SHA-256 digests, and 8 replayed Paddock Observations:
$env:PYTHONPATH='D:\FlowTracer\backend'
& 'D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe' 'D:\Paddock\docs\backend\sources\verify_flowtracer_f1_acquisitions.py'

# 2. Verify compatibility with the earlier single-source FIA baseline verifier:
& 'D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe' 'D:\Paddock\docs\backend\sources\verify_capture.py'
```
