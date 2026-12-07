# WP-4: Multimodal Event Extraction Design (Web + Social + Poster OCR + Conflict Guard)

**2026-12-07 · Agent B (`@ig-multimodal-lead`) · Paddock Sprint 003 (WP-4)**

This document describes the WP-4 multimodal extraction architecture in `backend/acquirers/multimodal/`, turning heterogeneous Web pages, RSS/iCal feeds, Instagram posts, and event posters into Paddock v1.2 `POST /v1/observations` payloads with strict unknown-field preservation and conflict evidence retention.

---

## 1. Pipeline Overview

```text
  WebCaptureInput ──▶ WebEventParser (JSON-LD -> iCal -> RSS/Atom -> OpenGraph -> Scrapling CSS) ──┐
  InstagramPost   ──▶ SocialPostParser (9+ fields, 2025/26 Driver NER, booking_status) ────────────┼─▶ ConflictGuard ─▶ MultimodalExtractionResult (Paddock v1.2 Observation)
  PosterImage     ──▶ PosterOCRAdapter (Vision API / LocalHostOCR) ─▶ StructuredCaptionPosterMerger ┘
```

All URLs entering or leaving any stage pass through `assert_allowed_platform_url()`, enforcing strict exclusion of Xiaohongshu and WeChat Official Accounts, and HTTPS URLs (`<= 2048` chars) are verified before emitting Paddock `Observation` payloads.

---

## 2. Multi-Strategy `WebEventParser` (`web_event_parser.py`)

`WebEventParser` runs five deterministic extraction strategies without dynamic browser execution (`BROWSER_DYNAMIC_ENABLED = False`):
1. **`JSON-LD` (`schema.org/Event`, `ExhibitionEvent`, `SocialEvent`, `SportsEvent`, `SaleEvent`)**: Parses `<script type="application/ld+json">` (including `@graph` arrays) via `scrapling.parser.Selector`, mapping `offers.availability` (`InStock` -> `open`, `SoldOut` -> `sold_out`, `PreOrder` -> `announced`) and `eventStatus`.
2. **`iCal / VEVENT` (`text/calendar`)**: Pure-Python RFC 5545 line-unfolding parser extracting `SUMMARY`, `DTSTART`/`DTEND` with `TZID` timezone conversion to UTC, `LOCATION`, `ORGANIZER`, `URL`, and `STATUS` (`CANCELLED` -> `cancelled`).
3. **`RSS 2.0 / Atom 1.0`**: XXE-safe parsing via `defusedxml.ElementTree`, extracting `<item>` / `<entry>` titles, links, publication dates, descriptions, and date/location/driver signals.
4. **`OpenGraph` & `<meta>`**: Extracts `og:title`, `og:description`, `og:url`, `og:image:secure_url`, `og:site_name`, and `article:published_time` via `Selector`.
5. **`Scrapling 0.4.15` CSS Selectors**: Supports per-source custom CSS selector maps (`title`, `date`, `venue`, `summary`, `organizer`, `booking_url`) with semantic HTML fallbacks (`h1`, `time`, `.venue`, `a[href*="book"]`).

---

## 3. `SocialPostParser`: 9+ Fields, Driver NER & `booking_status` Separation (`social_post_parser.py`)

`SocialPostParser` extracts all WP-4 structured fields from `InstagramPost`:
- **`title`**, **`activity_category`** (covering all 7 non-race categories), **`kind`**, **`organizer`** (caption attribution or `InstagramAccountRegistry` fallback), and **`team`** (`None` for independent/sponsor events so non-team organizers map cleanly).
- **`venue`** & **`region`**: Parsed from explicit `Venue:`/`Location:` lines, `location_name` metadata, and the F1 host-city gazetteer (`KNOWN_REGIONS`).
- **`start_date` / `end_date` / `starts_at` / `ends_at` / `time_zone`**: Multi-format date and time-window extraction with IANA timezone mapping (`BST`/`GMT` -> `Europe/London`, `JST` -> `Asia/Tokyo`, etc.).
- **`drivers`**: Deterministic NER against `F1_DRIVER_ROSTER_2025_2026` (24 2025/2026 grid drivers and canonical aliases).
- **`official_announcement_url`**, **`booking_url`**, and **`booking_channel`**.
- **Strict Separation of `booking_status` vs `lifecycle`**:
  - `booking_status` ∈ `{unknown, announced, open, waitlist, sold_out, reopened, closed}`.
  - `lifecycle` ∈ `{scheduled, postponed, cancelled, completed}`.
  - A sold-out event keeps `lifecycle="scheduled"` and `booking_status="sold_out"`, allowing iOS and notification feeds to distinguish "tickets gone / waitlist open" from "event cancelled".

---

## 4. Pluggable `PosterOCRAdapter` & Unknown-Field Preservation (`poster_ocr.py`)

`PosterOCRAdapter` orchestrates `PosterOCRBackend` implementations:
1. **`OpenAICompatibleVisionOCR`**: Calls an HTTPS Vision `/chat/completions` endpoint when `PADDOCK_VISION_API_URL` and `PADDOCK_VISION_API_KEY` are configured (zero hardcoded keys; fails closed to `PosterOCRStatus.UNAVAILABLE` if unconfigured).
2. **`LocalHostOCR`**: Probes host `tesseract` (`shutil.which("tesseract")`) and Windows `Windows.Media.Ocr.OcrEngine` (empirically verified available on this Windows host with `en-GB` and `zh-Hans-CN`), degrading cleanly to `PosterOCRStatus.UNAVAILABLE` when no engine or local image bytes are available.

`StructuredCaptionPosterMerger` combines social caption metadata with OCR text:
- Fills missing fields (`venue`, `region`, `start_date`, `end_date`, `drivers`, `booking_url`) when explicitly observed in the poster text.
- **Never fabricates unknown fields**: if neither caption nor poster specifies `start_date`, `venue`, or `booking_url`, those fields remain `None` (and `booking_status` remains `unknown`).

---

## 5. `ConflictGuard` & Paddock v1.2 Output (`conflict_guard.py`, `extractor.py`)

When Web, Instagram caption, and Poster OCR claims disagree on semantic truth fields (`organizer`, `region`, `venue`, `start_date`, `end_date`, `booking_url`, `booking_status`, `lifecycle`):
- Equivalent formatting (whitespace/casing differences) does **not** trigger false conflicts.
- Genuine disagreements (e.g., poster OCR `2026-05-02` vs caption `2026-05-03`) populate `conflict_evidence` with **every raw conflicting claim**:
  ```json
  {
    "source_id": "ig-heineken-poster",
    "field": "start_date",
    "value": "2026-05-02",
    "source_url": "https://www.instagram.com/p/C_hk_miami/",
    "observed_at": "2026-04-10T15:00:00+00:00",
    "evidence_sha256": "<64-hex sha256>"
  }
  ```
- Sets `requires_review = True` while selecting the highest-authority provisional value deterministically.
- `MultimodalEventExtractor.extract_from_instagram_post()` and `.extract_fused_event()` emit complete Paddock v1.2 `POST /v1/observations` JSON payloads (`.to_observation_payload()` / `.to_observation_in()`).
