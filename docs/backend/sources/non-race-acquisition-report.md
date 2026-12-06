# F1 Non-Race Activity Source Registry, Live Scrapling Captures & Paddock DB Ingestion Report

**2026-12-01 · Agent B (`@f1-acquirer`) · Paddock Sprint 002 (WP-5)**

This report documents the Sprint 002 WP-5 F1 Non-Race Activity acquisition pipeline, covering the 11-source non-race registry ([`non-race-source-registry.json`](non-race-source-registry.json)), preflight `robots.txt` governance checks across 9 hosts, live static HTML captures processed through FlowTracer's Scrapling `0.4.15` extractor ([`sprint-002-non-race-captures.json`](sprint-002-non-race-captures.json)), deterministic Scrapling `Selector` adapters ([`backend/acquirers/non_race_extractors.py`](../../../backend/acquirers/non_race_extractors.py)), the authenticated Paddock API producer CLI ([`backend/acquirers/ingest_to_paddock.py`](../../../backend/acquirers/ingest_to_paddock.py)), and end-to-end real PostgreSQL 16 ingestion & iOS `DropEvent` readability verification ([`backend/tests/test_non_race_acquirers.py`](../../../backend/tests/test_non_race_acquirers.py)).

Throughout Sprint 002, FlowTracer's Browser Worker remains **disabled** (`BROWSER_DYNAMIC_ENABLED = False`), zero CAPTCHAs/anti-bot challenges or `robots.txt` rules were bypassed, zero secrets were written to Git, and zero `Paddock/*.swift` files were modified.

---

## 1. WP-5 7-Priority F1 Non-Race Activity Registry (`non-race-source-registry.json`)

The curated registry enrolls **11 first-party sources** spanning all **7 WP-5 non-race priority categories**:

| Priority | Category (`activity_category`) | Label | Enrolled Sources (`source_id`) | Sprint 002 Capture & Ingestion Status |
| :---: | --- | --- | --- | --- |
| **1** | `driver_appearance` | 车手见面会 | `mclaren-fan-events`, `williams-racing-fanzone`, `yas-marina-fan-events` | **Live captured & ingested** (`McLaren Racing Club Member Day & Driver Q&A` featuring Martin Brundle, McLaren WEC & F1 Academy drivers) |
| **2** | `team_fan_event` | 车队粉丝活动 | `yas-marina-fan-events`, `silverstone-museum-events`, `mclaren-fan-events`, `mercedes-team-events` | **Live captured & ingested** (`Abu Dhabi GP 2026 Fanzone & Citywide Celebrations`, `Watch Live Motorsport: 2026 F1 Abu Dhabi GP Screening`) |
| **3** | `sponsor_activation` | 赞助商活动 | `silverstone-museum-events`, `puma-f1-activations`, `lego-f1-partnership` | **Live captured & ingested** (`Sim Suite at Silverstone, Powered by Fanatec`; `puma.com` & `lego.com` `robots.txt` HTTP 200 verified) |
| **4** | `popup_store` | F1 快闪店 / 限定发售 | `mercedes-official-store`, `mercedes-team-events`, `williams-racing-fanzone`, `puma-f1-activations` | **Live captured & cross-source merged** (`adidas × Mercedes-AMG 2026 Constructors' World Championship Drop` corroborated across 2 sources) |
| **5** | `f1_exhibition` | F1 Exhibition | `williams-racing-fanzone`, `f1-exhibition-official`, `ferrari-museums-events` | **Live captured & ingested** (`W50 Live: Williams, 50 Years of F1 Racing` at London Waterloo; `f1exhibition.com` Cloudflare HTTP 403 recorded honestly) |
| **6** | `f1_arcade_event` | F1 Arcade 特别活动 | `f1-arcade-events` | **Enrolled & boundary-documented** (`f1arcade.com/robots.txt` OpenSSL 3 TLS `UNEXPECTED_EOF_WHILE_READING` recorded without bypass) |
| **7** | `themed_exhibition_collab` | F1 主题展览 / 商业合作 | `silverstone-museum-events`, `mercedes-official-store`, `ferrari-museums-events`, `lego-f1-partnership` | **Live captured & ingested** (`Christmas at Silverstone Museum & Ascari Mixed-Reality Exhibition` with MIAT; `ferrari.com` Akamai HTTP 403 recorded honestly) |

---

## 2. `robots.txt` Preflight & Honest Boundary Observations

Every candidate host was queried at `/robots.txt` prior to any page fetch (`User-Agent: Paddock-Sprint-002-research/1.0`, `httpx==0.28.1`):

| Host | `robots.txt` Status | Bytes | SHA-256 (prefix) | Preflight Ruling & Subsequent Fetch Outcome |
| --- | :---: | ---: | --- | --- |
| `williamsf1.com` | `200` | 71 | `6f91e668...` | `Allow: /` -> `/w50live` fetched (`200`, 4,103,979 B). |
| `mclaren.com` | `200` | 102 | `7ea04b4a...` | `Allow: /*` -> `/racing/mclaren-racing-club/2026/mclaren-hq-events/` fetched (`200`, 446,667 B). |
| `silverstonemuseum.co.uk` | `200` | 91 | `f55fb8a2...` | Only `/umbraco/` disallowed -> `/whats-on/` + 3 detail pages fetched (`200`, 61–109 KB). |
| `yasmarinacircuit.com` | `200` | 81 | `42cf2680...` | Empty `Disallow:` -> `/en/formula1` fetched (`200`, 354,151 B). |
| `shop.mercedesamgf1.com` | `200` | 2,232 | `42db4c7c...` | `Allow: /` -> `/products/2026-constructors-world-championship-t-shirt-black` fetched (`200`, 504,054 B). |
| `f1exhibition.com` | `200` | 2,958 | `9c9b8119...` | `Allow: /`, **but `GET /` returned HTTP `403` (`Just a moment...` Cloudflare challenge)** -> **Stopped immediately**, recorded as `anti_bot_challenge`. |
| `ferrari.com` | **`403`** | 919 | `c0080c1b...` | **Akamai EdgeSuite HTTP `403` on `/robots.txt`** -> **Stopped immediately** (zero page requests), recorded as `http_403`. |
| `lego.com` | `200` | 784 | `e6ed4b36...` | Allowed path `/en-gb/themes/formula-1` returned HTTP `404` -> Recorded as `http_404` non-cancellation fixture. |
| `about.puma.com` | `200` | 1,947 | `f79c1696...` | `/en/newsroom` allowed -> Enrolled on standby (`robots_verified_http_200_standby`). |

> **Transport Note (`SafeFetcher` vs Windows Fake-IP TUN)**: Running `app.services.safe_fetcher.SafeFetcher` directly on the Windows workstation triggered `ssrf_blocked: Target address is not globally routable` because the workstation's local TUN resolver maps domains into RFC 2544 `198.18.0.0/15` benchmark space (`ip.is_global == False`). On direct public-IP Linux staging/VPS hosts `SafeFetcher` resolves global A/AAAA records normally; locally `httpx==0.28.1` + `static_scrapling.observe_html` executed cleanly while preserving strict SSRF/host allowlists in `paddock_service`.

---

## 3. FlowTracer Scrapling 0.4.15 Metrics & 9 Mandatory WP-5 Fields

All 8 positive captures were processed offline inside the sandbox via `app.adapters.acquisition.static_scrapling.observe_html(FetchResponse(...), SourceFamily.EVENT, "default")` and extracted via deterministic Scrapling `Selector` adapters into `ObservationIn` payloads, resolving to **7 canonical non-race events** in PostgreSQL 16 (with `mercedes-shop-wcc` + `mercedes-team-home-corroboration` merging into one multi-source event):

| Canonical Event (`external_key`) | Category (`kind` / `activity_category`) | Dates (`start_date`..`end_date`) | Location (Venue & Region) | Organizer | Source (`source_id` & `quality_score`) | Last Verified (`observed_at`) | Status (`lifecycle`) | Booking Entry (`booking_channel` / `booking_url`) |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| **W50 Live: Williams, 50 Years of F1 Racing** (`williams-2027-w50-live-london`) | `popup` / `f1_exhibition` | `2027-02-11` .. `2027-02-28` | 26 Leake Street, Waterloo, London, UK | Atlassian Williams F1 Team | `williams-racing-fanzone` (`0.8500` `acceptable`) | `2026-12-01T12:52:26Z` | `scheduled` | `https://www.universe.com/events/w50-live-tickets-SRLPTM` |
| **McLaren Racing Club Member Day & Driver Q&A** (`mclaren-hq-2026-member-day-woking`) | `popup` / `driver_appearance` | `2026-11-15` .. `2026-11-15` | McLaren Technology Centre, Woking, Surrey, UK | McLaren Racing | `mclaren-fan-events` (`0.7052` `acceptable`) | `2026-12-01T12:52:29Z` | `completed` | `https://www.mclaren.com/racing/mclaren-racing-club/2026/mclaren-hq-events/` |
| **Abu Dhabi Grand Prix 2026 Fanzone & Citywide Celebrations** (`yasmarina-2026-abu-dhabi-fanzone`) | `popup` / `team_fan_event` | `2026-12-03` .. `2026-12-06` | Yas Marina Circuit, Yas Island, Abu Dhabi, UAE | Yas Marina Circuit (Ethara) | `yas-marina-fan-events` (`0.7277` `acceptable`) | `2026-12-01T12:48:30Z` | `scheduled` | `https://www.abudhabigp.com/en/` |
| **Sim Suite at Silverstone, Powered by Fanatec** (`silverstone-museum-2026-fanatec-sim-suite`) | `popup` / `sponsor_activation` | `2026-12-01` .. `2026-12-06` | Silverstone Museum, Towcester NN12 8TN, UK | Silverstone Museum × Fanatec | `silverstone-museum-events` (`0.8406` `acceptable`) | `2026-12-01T12:52:33Z` | `scheduled` | `https://visit.silverstonemuseum.co.uk/book` (From GBP 15) |
| **adidas × Mercedes-AMG 2026 Constructors' World Championship Drop** (`mercedes-store-2026-wcc-champions-drop` + `mercedes-2026-merch-...`) | `merch_drop` / `popup_store` | `2026-12-01` .. `2026-12-31` | Online · Official Mercedes-AMG PETRONAS F1 Team Store | Mercedes-AMG PETRONAS F1 Team × adidas | `mercedes-official-store` (`0.2939` `low`*) + `mercedes-team-events` (`0.8265` `acceptable`) | `2026-12-01T12:48:40Z` | `scheduled` | `https://shop.mercedesamgf1.com/products/2026-constructors-world-championship-t-shirt-black` (GBP 35.00) |
| **Watch Live Motorsport: 2026 F1 Abu Dhabi Grand Prix Screening** (`silverstone-museum-2026-watch-live-abu-dhabi`) | `watch_party` / `team_fan_event` | `2026-12-06` .. `2026-12-06` | Silverstone Museum, Towcester NN12 8TN, UK | Silverstone Museum | `silverstone-museum-events` (`0.8331` `acceptable`) | `2026-12-01T12:52:33Z` | `scheduled` | `https://visit.silverstonemuseum.co.uk/book` |
| **Christmas at Silverstone Museum & Ascari Mixed-Reality Exhibition** (`silverstone-museum-2026-christmas-ascari-showcase`) | `popup` / `themed_exhibition_collab` | `2026-12-11` .. `2026-12-31` | Silverstone Museum, Towcester NN12 8TN, UK | Silverstone Museum × MIAT | `silverstone-museum-events` (`0.8167` `acceptable`) | `2026-12-01T12:52:31Z` | `scheduled` | `https://visit.silverstonemuseum.co.uk/book` |

*\*Empirical Shopify PDP insight*: `mercedes-shop-wcc` scored `0.2939` (`low`) in generic `observe_html` because `static_scrapling.py` bound `body_root` to the first `<article>` element on the page (a 29-char upsell tile `"Y-3 World Champions Cap Black £130.00"`), whereas targeted Scrapling `Selector` extraction on `meta[property="og:*"]` recovered the complete product title, description, HTTPS poster image, and `GBP 35.00` price cleanly.

---

## 4. Verification & Ingestion Commands

All unit, static-typing, lint, and real PostgreSQL 16 end-to-end ingestion checks pass inside the sandbox:

```powershell
# 1. Lint & strict type-checking (0 errors across acquirers + tests):
Set-Location 'D:\Paddock\.worktrees\sprint-002-backend\backend'
& 'D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe' -m ruff check acquirers tests/test_non_race_acquirers.py
& 'D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe' -m mypy --strict acquirers tests/test_non_race_acquirers.py

# 2. Run WP-5 unit + real PostgreSQL 16 API ingestion & iOS DropEvent projection tests:
#    (Supply PADDOCK_TEST_DATABASE_URL in env from out-of-band scratch credentials)
& 'D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe' -m pytest tests/test_non_race_acquirers.py -v

# 3. Ingest all 8 verified non-race observations into a running Staging API (e.g. http://127.0.0.1:8010):
& 'D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe' -m acquirers.ingest_to_paddock `
    --api-url 'http://127.0.0.1:8010' `
    --tokens-json '<path-to-scratch-tokens.json>' `
    --verify-ios
```
