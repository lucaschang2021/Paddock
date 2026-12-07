# Paddock Sprint 003 — WP-3 Global Source Discovery Report

**Work Package**: WP-3 (`global-discovery`)  
**Branch / Worktree**: `feat/sprint-003-backend` (`D:\Paddock\.worktrees\sprint-003-backend`)  
**Generated At**: `2026-12-07T01:27:13Z`  
**Dynamic Browser Policy**: `BROWSER_DYNAMIC_ENABLED = False` (`native_static` only; zero CAPTCHA / WAF / `robots.txt` bypasses)  
**Hard Denylist**: Strictly excludes Xiaohongshu (`xiaohongshu.com`, `xhslink.com`, `xhscdn.com`, 小红书) and WeChat Official Accounts (`mp.weixin.qq.com`, `weixin.qq.com`, `wechat.com`, `wx.qq.com`, 微信公众号) across both `growth_engine.py` and `async_verifier.py`.

---

## 1. Executive Summary & Live Run Metrics

| Metric | Measured Live Value | Target / Gate |
|---|---|---|
| Total candidate sources in registry | **115** (108 seeds + 7 auto-discovered feeds) | `>= 100` |
| HTTP endpoints probed live | **99** (`16` Line A IG deferred to WP-2 adapters) | — |
| **Live-verified active sources (`HTTP 200` + `robots_allowed=true` + 2-pass stable)** | **76** | `>= 30` |
| WAF / Anti-bot blocked (honestly stopped, zero bypass) | **8** | Honest logging |
| `robots.txt` `Disallow` respected | **1** (`feverup.com/en/london`) | Strict respect |
| Rejected (empty JS shell / 404 / 202 / network timeout / invalid XML) | **14** | Never promoted |
| Xiaohongshu / WeChat domains in registry or active sources | **0** | `0` (Hard denylist) |
| Discovered candidate F1 activities/items (`JSON-LD` / `RSS` / `HTML meta`) | **135** | Ready for WP-6/WP-7 |
| Concurrent verification wall-clock time (`max_concurrency=24, max_per_host=1`) | **29.12 s** | — |
| Estimated sequential time (sum of per-source `robots.txt` + 2-pass latencies) | **728.441 s** (~12.1 min) | — |
| **Measured concurrency speedup factor** | **25.02x** | 100x-class pipeline |

---

## 2. Three Parallel Discovery Lines Breakdown

| Discovery Line | Candidates | Verified Active | Adapter Required | WAF Blocked | `robots_disallowed` | Rejected |
|---|---:|---:|---:|---:|---:|---:|
| **Line A — Instagram Ecosystem** (`line_a_instagram`) | 16 | 0 | 16 | 0 | 0 | 0 |
| **Line B — Official Circuits, Teams, Museums, Arcade & Exhibition** (`line_b_official_ecosystem`) | 68 | 54 | 0 | 4 | 0 | 10 |
| **Line C — Open Web, Sponsors, Ticketing & Auto-Discovered RSS/Sitemap** (`line_c_open_discovery`) | 31 | 22 | 0 | 4 | 1 | 4 |
| **Total** | **115** | **76** | **16** | **8** | **1** | **14** |

### Verified Active Sources by Platform (`76` total)
- **Web (`native_static` HTML + Scrapling `0.4.15` + JSON-LD)**: `63` verified sources (covering F1 GP circuits worldwide, F1 Exhibition/Arcade, constructor fan clubs & stores, motorsport museums, sponsor newsrooms, and public ticketing pages).
- **RSS / Atom Feeds**: `12` verified feeds (`5` curated motorsport RSS feeds + **`7` official RSS/Atom feeds automatically discovered via `<link rel="alternate">` self-growth** from `bahraingp.com`, `f1miamigp.com`, `autodromoimola.it`, `circuitoftheamericas.com`, `formula1.com/en/latest/all.xml`, `barbermuseum.org`, and `stories.hilton.com/feed`).
- **XML Sitemaps**: `1` verified sitemap (`https://www.silverstonemuseum.co.uk/sitemap.xml`, `quality_score = 0.80`).

### Coverage Across All 7 WP-5 Non-Race Categories
All 7 required WP-5 categories are covered across both the 115-candidate registry and the 76 verified active sources:
- `driver_appearance`
- `team_fan_event`
- `sponsor_activation`
- `popup_store`
- `f1_exhibition`
- `f1_arcade_event`
- `themed_exhibition_collab`

---

## 3. Source Self-Growth Closed Loop (`growth_engine.py`)

The self-growth loop connects discovered events directly to verified scheduler promotion:

1. **Event Discovered** (`DiscoveredEventSignal`): accepts HTML fragments, captions, outbound URLs, and `@mentions`.
2. **Organizer & Feed Extraction**: extracts `@handle` mentions (`line_a_instagram`), outbound organizer/ticketing URLs (`web_search_discovery.py`), and `<link rel="alternate" type="application/rss+xml|atom+xml">` / `.ics` iCal / `sitemap.xml` endpoints (`rss_ical_discovery.py`). WordPress `/comments/feed` noise is automatically filtered out.
3. **Hard Denylist + SSRF Guard** (`is_prohibited_source`, `validate_ssrf_url`, `check_dns_ssrf`): immediately rejects Xiaohongshu/WeChat domains & keywords, non-HTTP(S) schemes, credentials in URLs, non-standard ports, private/loopback/link-local/metadata hosts (`127.0.0.1`, `10.0.0.0/8`, `169.254.169.254`, `localhost`, `.internal`, `.local`), and non-global IP literals prior to any network request. (On Windows hosts running local Fake-IP TUN `198.18.0.0/15`, `allow_fake_ip_tun=True` records a diagnostic note while continuing to enforce private/loopback/metadata blocks.)
4. **Concurrent Async Live Verification** (`AsyncSourceVerifier` in `async_verifier.py`):
   - Per-host `asyncio.Semaphore(1)` politeness + global `asyncio.Semaphore(24)` concurrency.
   - Cached per-host `robots.txt` preflight (`urllib.robotparser.RobotFileParser`) honoring `Disallow` and `Crawl-delay`.
   - 2-pass HTTP `200` stability probe (`inter_pass_delay_seconds = 0.25s`) recording `pass1_sha256`, `pass2_sha256`, `response_sha256`, `latency_ms`, and Scrapling `0.4.15` `quality_score`.
5. **Fail-Closed Scheduler Promotion** (`promote_verified_candidate`): refuses promotion (`SourcePolicyError`) unless `verification_status == "verified"`, `http_status == 200`, `robots_allowed is True`, `stability_checks_passed is True`, `quality_score >= 0.25`, and valid 64-hex SHA-256 evidence exists.

---

## 4. Honest Audit of Blocked, Disallowed & Rejected Candidates (`23` total)

Per strict compliance, **zero** blocked or unstable endpoints were bypassed or counted as active:

### WAF / Anti-Bot Blocked (`8`)
- `https://www.yasmarinacircuit.com/en/formula1` — HTTP `403`
- `https://f1exhibition.com/` — HTTP `403` (Cloudflare)
- `https://www.ferrari.com/en-EN/museums` — `/robots.txt` HTTP `403` (Akamai WAF; zero page fetches)
- `https://f1store.formula1.com/en/` — HTTP `403`
- `https://www.tagheuer.com/us/en/` — HTTP `403`
- `https://www.theheinekencompany.com/newsroom` — `/robots.txt` HTTP `403`
- `https://castore.com/` — `/robots.txt` HTTP `403`
- `https://www.racefans.net/feed/` — `/robots.txt` returned WAF challenge (`robots_waf_or_forbidden_http_200`)

### `robots.txt` Disallowed (`1`)
- `https://feverup.com/en/london` — `robots_txt_disallow_rule` (respected immediately)

### Rejected (`14`)
- Empty JS SPA shells (`meaningful_chars < 60` without WP-3 dynamic browser): `grandprix.com.au`, `saudiarabiangp.com/en`, `williamsf1.com/posts`, `museonicolis.com/en/`, `corporate.mattel.com/news`
- HTTP 404 / 475 / 202: `mexicogp.mx/en/` (`404`), `f1lasvegasgp.com/` (`475`), `petersen.org/exhibitions` (`404`), `news.adidas.com/` (`202` queued/challenge)
- Network / TLS / Timeout: `sauber-group.com/` (`ConnectError`), `musee-national-automobile.fr/en/` (`ConnectError`), `yasalam.ae/` (`ConnectError`), `pirelli.com/tyres/en-ww/motorsport/f1/home` (`ReadTimeout`)
- Invalid RSS XML: `grandprix247.com/feed/` (`invalid_rss_atom_payload`)

---

## 5. Sample Newly Discovered F1 Non-Race Activities (`135` total)

Examples extracted live from verified `JSON-LD`, `RSS`, and `HTML meta` payloads in `docs/backend/sources/verified-active-sources.json`:
- **F1 Arcade UK (`json_ld`, `f1_arcade_event`)**: `NEW YEAR'S EVE PARTY` (`https://f1arcade.com/uk/watch-parties`)
- **F1 Arcade US (`html_meta`, `f1_arcade_event`)**: `F1® Arcade US | Formula 1® Racing Bar & Experience` (`https://f1arcade.com/us`)
- **Atlassian Williams F1 Team (`html_meta`, `f1_exhibition`)**: `W50 Live | Atlassian Williams F1 Team` (`https://www.williamsf1.com/w50live`)
- **McLaren Official Team Store (`html_meta`, `popup_store`)**: `FESTIVE OFFERS` (`https://www.mclarenstore.com/`)
- **Silverstone Museum (`html_meta`, `themed_exhibition_collab`)**: `https://www.silverstonemuseum.co.uk/whats-on/`
- **Barber Vintage Motorsports Museum (`rss_item`, `themed_exhibition_collab`)**: `NEW EXHIBITIONS AT BARBER VINTAGE MOTORSPORTS MUSEUM CELEBRATE DUCATI AND ...`, `The meticulous recreation of the iconic Lotus Type 49 chassis No. 1.`
- **Formula 1 Official RSS (`rss_item`, `team_fan_event`)**: `https://www.formula1.com/en/latest/all.xml`
- **Circuit of The Americas RSS (`rss_item`, `team_fan_event`)**: `https://circuitoftheamericas.com/feed/`
- **F1Destinations RSS (`rss_item`, `team_fan_event`)**: `https://f1destinations.com/feed/`

---

## 6. Owned Deliverables

- `backend/acquirers/discovery/__init__.py`
- `backend/acquirers/discovery/growth_engine.py`
- `backend/acquirers/discovery/async_verifier.py`
- `backend/acquirers/discovery/web_search_discovery.py`
- `backend/acquirers/discovery/rss_ical_discovery.py`
- `backend/tests/test_global_discovery.py`
- `docs/backend/sources/global-candidate-registry-100.json`
- `docs/backend/sources/verified-active-sources.json`
- `docs/backend/sources/global-discovery-report.md`
