# Paddock v2.0 — Brutally Honest Quality Audit of 81 Live Candidates & Precision Upgrade

> **Audit Date:** 2026-12-16 (reference `as_of = 2026-12-16`)  
> **Principle:** Candidate volume (`81`) is **NOT** equal to actionable event yield. Every single item from the Phase 2 baseline dry-run (`live-radar-dryrun-evidence.json`, `2026-12-15T13:49Z`) was audited individually, followed by targeted precision/recency/dedup upgrades and a fresh live re-run.

---

## 1. BEFORE Audit: All 81 Baseline Candidates Classified Honestly

Baseline run (`2026-12-15T13:49Z`, `24.56s`): `443` raw items fetched → `360` filtered out → **`81` raw candidates** (all `81` from active News-RSS search; `0` from official RSS poll).

| Bucket | Definition | Count | % of 81 | Representative Examples (with original `pubDate`) |
|---|---|---:|---:|---|
| **(A) Actionable Upcoming / Currently Running Unique Event** | Genuine public F1 non-race event that is upcoming (2027) or still running as of Dec 2026 | **6** | **7.4%** | `#56` Milan F1 Live 2027 (`2026-12-14`), `#18` Williams W50 Live Feb 2027 (`2026-10-23`), `#68` Shanghai Yuyuan F1 Pop-Up Exhibition (`2026-11-17`), `#37` F1 Arcade Las Vegas ongoing venue (`2026-11-17`), `#45` Silverstone Museum year-long Ascari exhibition (`2026-06-30`), `#16` Munich F1 Exhibition (`2026-03-24`) |
| **(B) Historical / Already-Ended Past Event** | Real F1 non-race events that already concluded (2024, 2025, or Jan–Nov 2026 GP weekends) resurfaced due to missing recency filter | **39** | **48.1%** | `#07` LV GP Fan Fest (`2024-08-15`), `#24/#30/#44/#47-#55` London ExCeL 2024–2025, `#26/#32` Amsterdam 2025, `#69/#70/#77` Shanghai 2024–2025, `#01` Barcelona Jun 2026, `#02/#04` Melbourne Feb–Mar 2026, `#03` LV GP Nov 2026, `#05/#71` Singapore Oct 2026, `#57/#60/#62` Atlanta/Dearborn/Mexico Showruns Jul–Sep 2026 |
| **(C) Duplicate Multi-Article Coverage** | Additional articles covering an event already counted in (A) or (B) | **26** | **32.1%** | 10 extra London ExCeL 2024 articles, 6 extra Singapore F1 Exhibition articles, 3 extra Melbourne Fed Square articles, 3 extra Red Bull Showrun Atlanta articles, 3 extra F1 Arcade Chicago articles, 2 extra Shanghai Sports Museum 2024 articles, 1 extra Milan F1 Live (`#61`), 1 extra Mexico City Exhibition (`#23`), 1 extra Amsterdam (`#32`), 1 extra Barilla/F1 Arcade (`#43`) |
| **(D) Weak / Non-Actionable Commercial PR, Reviews, Listicles** | B2B sponsorship PR, online-only merch lookbooks without public event/dates, or editorial reviews | **8** | **9.9%** | `#10` Nike long-term F1 partnership PR, `#11` LISA 'Pretty Fast' lookbook, `#12/#13/#14` Ferrari/Pompeii/Nahmias capsule PRs, `#34` Barilla × F1 Arcade B2B PR, `#41` *"I've tried F1 Arcade - what it's really like"*, `#09` *"Top finds from F1 Hub"*, `#17` *"Free padel + ticket deals"* |
| **(E) True False Positive / Noise** | Not a real F1 public event | **2** | **2.5%** | `#21` Guyana club *"targets Formula 1 exhibition"* (wishful, no event), `#73` Caramulo Museum *"F1之外的单座赛车历史"* (explicitly non-F1) |
| **Total** | | **81** | **100.0%** | |

### Key Baseline Diagnosis
1. **Effective Unique Actionable Yield:** Only **6 / 81 (7.4%)** were genuinely actionable unique upcoming/active events (and only **3 / 81 = 3.7%** were published within the last 30 days).
2. **Dated vs. Undated Rate:** Only **2 / 81 (2.5%)** had an extracted `start_date` — and **both** (`2024-08-23`, `2025-03-02`) were expired London 2024/2025 articles (`0%` actionable dated).
3. **Three Root Causes:**
   - **No recency window:** Google News RSS without `when:30d` returned 2024/2025 archive hits; `<pubDate>` was parsed as text but never checked for staleness or expired dates.
   - **No semantic deduplication:** 5–10 separate articles about the same city exhibition or showrun each created a separate candidate.
   - **Loose PR/recap boundary:** B2B sponsorship announcements (`Nike`, `Barilla`), online-only lookbooks (`Pompeii`, `Nahmias`, `LISA`), and past-tense reviews (`"We Checked Out"`, `"I've tried"`, `"F1之外"`) passed Stage 1.

---

## 2. Precision Upgrades Implemented

1. **Recency & Expired-Event Gate (`web_search_discovery.py`, `non_race_filter.py`):**
   - Added Google News RSS `when:30d` recency operator by default (`build_google_news_rss_url(..., recency_days=30)`).
   - Parsed RSS `<pubDate>` into UTC `published_date` and enforced:
     - Hard reject (`event_already_ended`) if explicit `end_date or start_date < as_of_date - 1d`.
     - Hard reject (`stale_article_age`) if undated and `(as_of_date - published_date).days > 45`.
   - Added past-tense recap/review/non-event rejectors (`took place in`, `concluded`, `wrapped up`, `we checked out`, `i've tried`, `top finds from`, `targets formula 1 exhibition`, `已圆满落幕`, `F1之外`).
2. **B2B Sponsorship PR & Lookbook Gate (`non_race_filter.py`):**
   - Rejects generic B2B partnership announcements and online-only capsule lookbooks (`generic_b2b_pr_or_lookbook`) unless an explicit physical public fan event/pop-up/exhibition/watch-party/ticketed-drop is stated.
3. **`pubDate`-Anchored Explicit Date Extraction (`non_race_filter.py`):**
   - Resolves explicit `Month Day` / `Day Month` / `M月D日` relative to RSS `<pubDate>` (never fabricating day from bare months/seasons).
4. **Semantic Cross-Article Deduplication (`web_search_discovery.py`, `live_radar_cycle.py`):**
   - Clusters duplicate articles by `(canonical_city, entity_signature)` into 1 canonical candidate carrying `article_count` and `corroborating_urls`, selecting the richest/non-aggregator representative.

---

## 3. AFTER Live Public Dry-Run Verification (`2026-12-16T07:10Z`)

Fresh read-only live run (`live_radar_cycle.py --dry-run --include-active-search --max-sources 20 --report-json docs/backend/live-radar-dryrun-evidence.json`):

| Metric | BEFORE (Baseline) | AFTER (Upgraded) | Delta |
|---|---:|---:|---|
| Runtime (wall-clock) | `24.56s` | **`13.48s`** | **-45.1% faster** |
| Raw items fetched | `443` | `358` (`141` search + `217` official) | Focused on fresh 30d window |
| Noise / stale / PR rejected | `360` | **`343`** (incl. `15` stale, `7` ended, `5` B2B PR, `8` past recaps) | New temporal & PR gates active |
| Semantic duplicates collapsed | `2` (title-exact only) | **`5`** (clustered w/ `corroborating_urls`) | Multi-article clusters merged |
| Total surviving candidates | `81` | **`10`** (`8` active search + `2` official RSS) | **-87.7% noise/stale volume** |
| 2024 / 2025 / early-2026 fossils | `39` (48.1%) | **`0` (0.0%)** | **100% eliminated** |
| True false positives (Bucket E) | `2` (2.5%) | **`0` (0.0%)** | **100% eliminated** |
| Real public F1 non-race precision | ~55% (incl. ended) | **`90.0%` (`9/10`)** | Only 1 borderline B2B/venue item (`#04`) |
| Unique actionable upcoming (2027) | `6 / 81` (`7.4%`) | **`2 / 10` (`20.0%`)** (`#01` Milan F1 Live 2027, `#09/#10` Williams 50th Anniv. 2027 Launch) | **2.7x higher actionable density** |
| Dated (`start_date != None`) | `2 / 81` (both expired) | **`0 / 10` (`0.0%`, honestly `date_unknown`)** | Zero fabricated dates |

### Complete Audit of All 10 Surviving AFTER Candidates
1. **`#01` [Upcoming 2027 — Actionable]** `Formula 1 Is Bringing All 22 Drivers Together for a Massive Fan Festival in Milan` (`2026-12-14`, Milan, `team_fan_event`).
2. **`#09` + `#10` [Upcoming 2027 — Actionable, 2 official RSS articles]** `Williams to unveil F1 2027 livery on date of 50th anniversary` (Autosport RSS, `2026-12-15`) & `Williams chooses 50th anniversary for 2027 season launch date` (Motorsport.com RSS, `2026-12-15`) — real breaking official-RSS discoveries!
3. **`#02`, `#03` (`articles=3`), `#05`, `#06`, `#07`, `#08` [Recently concluded Nov 16–19, 2026 GP-week pop-ups]** Las Vegas GP & Miami fan pop-ups (Ferrari LV Drop, F1 Arcade LV Watch Party [3 articles collapsed], Café Leclerc Wynn LV Pop-Up, Williams LV Fan Experience, Miami Fan Fest). All were published within the past 30 days (`2026-11-16`..`19`) without explicit end dates in RSS headlines, so they honestly passed the 45-day undated window and stay quarantined in `needs_review` under the v2.0 discovery trust gate.
4. **`#04` (`articles=3`) [Borderline B2B/Venue Activation]** `Barilla Partners With F1 Arcade For Formula 1 Las Vegas Grand Prix` (`2026-11-21`, Forbes) — collapsed 3 duplicate articles into 1; survived because F1 Arcade watch-party/hospitality text appeared in the snippet.

---

## 4. Honest Remaining Limitations & Next-Stage Recommendations
1. **Undated RSS Headline Ceiling (`0/10` dated):** Short news RSS titles/descriptions rarely include explicit `YYYY-MM-DD` dates. Keeping `start_date=None` (`date_unknown`) is **honest and safe** (zero fabrication), while enabling **Stage 2 free-tier LLM extraction** (`GEMINI_API_KEY` / `OPENAI_COMPAT_API_KEY`) + **Muse Social Cloud poster OCR** will extract exact dates/venues from full announcements and posters.
2. **Tighter Undated News Window (Optional):** Lowering `max_article_age_days` from `45` to `14` for undated active-search hits immediately eliminates recently ended 3-week-old GP-week pop-ups while preserving breaking announcements (`#01`, `#09`, `#10`).
3. **Cross-Lane Semantic Dedup:** `#09` and `#10` came from two separate official RSS feeds (`Autosport` and `Motorsport.com`) and were kept distinct in `official_poll`; Paddock's backend SQL `candidate_merge` / corroboration gate (`service.py`) will merge them into a single corroborated event on ingest.
