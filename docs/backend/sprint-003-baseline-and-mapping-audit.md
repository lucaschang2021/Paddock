# Paddock Sprint 003 — Baseline Recovery & Astra iOS Mapping Audit

**Date**: 2026-12-07
**Worktree**: `D:\Paddock\.worktrees\sprint-003-backend` (`feat/sprint-003-backend`, branched from `feat/sprint-002-backend @ 56a2083`)
**FlowTracer Baseline**: `D:\FlowTracer-wt\paddock-sprint-001` (`feat/paddock-event-radar-v1 @ 7e6acf6c`)
**iOS Client Inspected (read-only)**: `codex/sprint-002-ios` (`Paddock/Domain/DropEvent.swift`, `Paddock/Domain/HTTPFlowTracerClient.swift`, `Paddock/Data/PaddockStore.swift`, `Paddock/UI/DiscoverView.swift`, `Paddock/UI/DropDetailSheet.swift`, `Paddock/UI/PaddockHome.swift`, `Paddock/UI/EventActions.swift`)

---

## 1. Baseline Verification Summary

1. **Git Baselines**:
   - Paddock backend baseline `feat/sprint-002-backend @ 56a2083` verified intact; isolated Sprint 003 worktree created at `D:\Paddock\.worktrees\sprint-003-backend` (`feat/sprint-003-backend`).
   - FlowTracer `origin/feat/paddock-event-radar-v1 @ 7e6acf6c` verified intact in `D:\FlowTracer-wt\paddock-sprint-001`; `main` untouched.
   - Astra's SwiftUI files (`Paddock/*.swift`, `Paddock.xcodeproj`, `PaddockUITests/`, `docs/frontend/*`) remain 100% untouched.
2. **Database & Test Baseline**:
   - PostgreSQL 16 container `paddock-pg16` running on `127.0.0.1:55432` (`paddock_test` and `paddock_staging`).
   - All 16 local database/unit tests from Sprint 002 (`test_migrations.py`, `test_api_contracts.py`, `test_idempotency_and_auth.py`, `test_intelligence_and_revisions.py`, `test_non_race_acquirers.py`) passed against PostgreSQL 16 before Sprint 003 changes.
   - `BROWSER_DYNAMIC_ENABLED` remains strictly `False` (fail-closed validator in `paddock_service/config.py`).

---

## 2. Astra iOS (`codex/sprint-002-ios`) Mapping Audit

Read-only inspection of Astra's SwiftUI client identified the following wire contracts and mapping gaps between Sprint 002 iOS (`HTTPFlowTracerClient.swift` / `DropEvent.swift`) and the Sprint 003 continuous intelligence backend:

### 2.1 Team Livery & Unknown Team / Independent Organizer (`team: null`)
- **Swift Client Reality**:
  - `DropEvent.swift` defines `let team: TeamLivery?` (optional) with 12 cases (`mercedes`, `ferrari`, `mclaren`, `redbull`, `aston_martin`, `alpine`, `williams`, `rb`, `haas`, `audi`, `cadillac`, `f1_official`).
  - `HTTPFlowTracerClient.swift` (`WireEvent.event()`) decodes `team: String?` via `team.flatMap(TeamLivery.init(rawValue:))`, cleanly yielding `nil` when `team` is `null` or unrecognized.
  - `DropDetailSheet.swift` renders `[event.team?.title, event.category.title].compactMap { $0 }.joined(separator: "  /  ")`, automatically omitting the team badge when `team == nil`.
- **Sprint 002 Backend Gap**:
  - `/v1/events` already supports `team: null`, but `/v1/ios/drop-events` (`ios_projection.py` + `IOSDropEventWire`) forced `team` into `{mercedes, ferrari, mclaren, redbull}` (defaulting unknown/independent organizers to `mercedes`, or `ferrari` when `accent_hex == E10600`).
  - Furthermore, `ios_projection.py` fallback summary defaulted to `'Formula 1'` when `organizer` was null without checking `region`/`venue`.
- **Sprint 003 Backend Resolution**:
  - `/v1/events`, `/v1/events/changes`, `/v1/notifications`, and `GET /v1/events/{event_id}` preserve `team: null` and `organizer` verbatim for independent organizers, sponsors, and venues (e.g., TAG Heuer, Heineken, F1 Arcade, Silverstone Museum).
  - `/v1/ios/drop-events` keeps default v1.1 backward compatibility (`team` in `{mercedes, ferrari, mclaren, redbull}` so existing Sprint 002 Swift v1.0/v1.1 decoders & contract tests never break), while adding an opt-in query parameter `preserve_null_team=true` that emits `team: null` (or all 12 `TeamLivery` values) directly for Sprint 003 iOS clients, plus neutral `summary` / `accentHex` handling (`77777D` / `#E10600` F1 mark safe fallback) when `team` is absent.

### 2.2 `organizer`, `region`, `venue`, and `drivers` Display Gaps
- **Swift Client Reality**:
  - `DropEvent.swift` has no `organizer`, `region`, `venue`, or `drivers` stored fields yet (`WireEvent` in `HTTPFlowTracerClient.swift` does not decode `organizer`).
  - As a result, `DiscoverView.swift:166` currently hardcodes `"\(event.statusText) · 主办方待公布"` and `DropDetailSheet.swift:230` hardcodes `LabeledContent("主办方", value: "待公布")`.
- **Sprint 003 Backend Resolution**:
  - Backend adds structured `region` (`VARCHAR(200)`), `venue` (`VARCHAR(300)`), `drivers` (`JSONB` array), `official_announcement_url` (`VARCHAR(2048)`), and `conflict_evidence` (`JSONB` array) to `event_revision` and all v1.2 API payloads (`EventWire`, `EventRevisionWire`, `/v1/events/changes`).
  - `service.py` auto-composes `location` from `venue` + `region` whenever `location` is omitted so `HTTPFlowTracerClient.swift` (`WireEvent.location`) always receives a clean display string without requiring Swift changes.
  - `ios_projection.py` enriches generated fallback `summary` text with organizer, venue/region, and driver context when `rev.summary` is absent.
  - **Action Note for Astra (Sprint 003 iOS)**: Decode `organizer`, `region`, `venue`, `drivers`, `official_announcement_url` from `WireEvent` to replace the hardcoded `"待公布"` label.

### 2.3 Separation of Event `lifecycle` vs `booking_status`
- **Swift Client Reality**:
  - `DropEvent.swift` models only `EventLifecycle` (`scheduled | postponed | cancelled | completed`).
  - `DropDetailSheet.swift` (`CountdownPanel`) shows `"已开放"` whenever `tick.date >= bookingStartTime` and `lifecycle == .scheduled`, even if tickets are actually `sold_out`, `waitlist`, or `reopened`.
- **Sprint 003 Backend Resolution**:
  - `booking_status` (`unknown | announced | open | waitlist | sold_out | reopened | closed`, default `unknown`) is stored independently from `lifecycle` (`scheduled | postponed | cancelled | completed`) in `paddock.event_revision`.
  - Upstream fetch failures (`http_403`, `http_404`, `http_429`, `http_5xx`, `timeout`, `robots_disallowed`, `anti_bot_challenge`) NEVER transition `lifecycle` to `cancelled` or alter `booking_status`.
  - State transitions on either `lifecycle` or `booking_status` emit atomic rows in `paddock.event_notification` (`event_created`, `schedule_revised`, `booking_opened`, `booking_sold_out`, `booking_reopened`, `event_postponed`, `event_cancelled`, `event_completed`).

### 2.4 Incremental Refresh Cursor (`since_seq`) vs Full Page Reload
- **Swift Client Reality**:
  - `HTTPFlowTracerClient.snapshot(previous:)` fetches `GET /v1/events?limit=100` across all pages with `If-None-Match`. Any single event update invalidates the page `ETag` and re-downloads the entire page.
  - `PaddockStore.refreshDetail(_:)` performs an extra per-item `GET /v1/events/{id}` when opening a detail sheet.
- **Sprint 003 Backend Resolution**:
  - Added monotonic sequence-backed `GET /v1/events/changes?since_seq=<int>&limit=<int>` returning changed events (`change_type`, `seq`, `notification_type`, full `event` snapshot, `next_seq`) with `ETag` / `304 Not Modified` support.
  - Added `GET /v1/notifications?since_seq=<int>&types=...&event_id=...&limit=<int>` for reliable, replayable booking/schedule change alerts with `next_seq` and `ETag` / `304`.

### 2.5 `last_verified_at` & Timestamp Formatting
- **Swift Client Reality**:
  - `DropEvent.swift` computes `lastVerifiedAt` as `sources.map(\.observedAt).max()`, and `HTTPFlowTracerClient.decoder` parses RFC 3339 UTC strings both with and without fractional seconds (`fraction.date(from:) ?? whole.date(from:)`).
  - `/v1/ios/drop-events` consumers using Foundation `.iso8601` strictly require whole-second UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`).
- **Sprint 003 Backend Resolution**:
  - `/v1/events`, `/v1/events/changes`, and `/v1/notifications` consistently compute `last_verified_at` as `max(sources[].observed_at)` and use RFC 3339 UTC strings (`Z`).
  - `/v1/ios/drop-events` continues using `format_ios_iso8601` (whole-second UTC `Z`).

### 2.6 Error Handling & Retry Semantics
- **Swift Client Reality**:
  - `HTTPFlowTracerClient.get(_:tag:)` expects `200`/`304` with `ETag`, treats `408, 429, 500, 502, 503, 504` as retryable (honoring integer `Retry-After` `0...5`), and decodes error bodies `{code, message}`.
  - `WirePage.nextCursor` rejects empty strings or lengths `> 512`.
- **Sprint 003 Backend Resolution**:
  - All new v1.2 endpoints return consistent `ErrorResponse(code, message)`, respect `If-None-Match` -> `304` with matching `ETag`, and keep cursors within `1..512` characters (or integer `next_seq` for monotonic feeds).


---

## 3. ADR-006: Sprint 003 Contract & Migration Versioning

Per coordinator approval (#49):
1. `paddock_service/__init__.py` & `paddock_service/config.py` bump `API_VERSION = "1.2.0"` and `EXPECTED_MIGRATION_HEAD = "0002_sprint003_continuous_intel"` (100% additive, wire-compatible superset of `1.1.0-rc1`).
2. `contracts/openapi-paddock-v1.1.yaml` remains untouched; `contracts/openapi-paddock-v1.2.yaml` documents `info.version: "1.2.0"` and all WP-1/WP-5 endpoints.
3. `tests/test_migrations.py` verifies `upgrade head (0002_sprint003_continuous_intel) -> downgrade 0001_paddock_v1_1 -> downgrade base -> upgrade head (0002_sprint003_continuous_intel)` on PostgreSQL 16.
4. `tests/test_api_contracts.py` validates `openapi-paddock-v1.2.yaml` alongside backward-compatibility assertions for all v1.1 endpoints and schemas.
