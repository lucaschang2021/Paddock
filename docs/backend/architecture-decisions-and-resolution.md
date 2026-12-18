# Paddock Event Radar v1.1 — Architecture Decisions & Entity Resolution

**Date:** 2026-12-01 · **Sprint:** 001 · **Owner:** Agent B (`@schema-architect`, Antigravity Swarm)

> [!IMPORTANT]
> **Scope & Honest Non-Production Disclosure:** Sprint 001 freezes the reconciled v1.1 API contract ([openapi-paddock-v1.1.yaml](../../contracts/openapi-paddock-v1.1.yaml)), isolated PostgreSQL 16 schema and constraint suite ([paddock-schema-v1.1.sql](../../contracts/paddock-schema-v1.1.sql), [check_paddock_v1_1.sql](../../contracts/check_paddock_v1_1.sql)), and pure deterministic domain policy in the isolated FlowTracer worktree `D:\FlowTracer-wt\paddock-sprint-001` on branch `feat/paddock-event-radar-v1` (commit `bba233ece23a1c31772c1bbd8a26c0e7b2268ef9`, `backend/app/domains/paddock_event_radar.py`). They reconcile backward-compatibly with the v1.0 baseline ([openapi.yaml](../../contracts/openapi.yaml), [paddock.sql](../../contracts/paddock.sql), [README.md](../../contracts/README.md)). No live Paddock HTTP server is deployed in Sprint 001, and the iOS 26 client continues to load its four bundled mock samples via `MockFlowTracerClient`.

---

## Reconciliation Summary: v1.0 Baseline vs. v1.1 Extension

The v1.0 baseline established core producer-to-reader separation (`GET /v1/events`, `GET /v1/events/{event_id}`, `POST /v1/observations`, `GET /v1/observations/{observation_id}`) and local date vs. exact instant semantics, but omitted editorial, constructor livery, geospatial, pricing, hierarchy, and FlowTracer provenance fields required by [DropEvent.swift](../../Paddock/Domain/DropEvent.swift), [AGENTS.md](../../AGENTS.md), and [DESIGN_SYSTEM.md](../frontend/DESIGN_SYSTEM.md).

`openapi-paddock-v1.1.yaml` and `paddock_v1_1` extend v1.0 **100% additively**:
- Every v1.0 request (`fiaCalendar` observation) and v1.0 reader path/operationId remains wire-compatible.
- Adds `GET /v1/events/{event_id}/revisions` (append-only revision audit trail) and `GET /v1/sources` (curated 5-tier F1 source registry).
- Extends `Facts` and `Event` with optional/nullable `team`, `summary`, `cover_title`, `edition`, `accent_hex`, `poster_url`, `announced_at`, `coordinates`, `pricing`, and `parent_event_id`.
- Extends `Observation` and `Attribution` with optional FlowTracer ACQ-1F provenance (`flowtracer_snapshot_id`, `flowtracer_raw_item_id`, `extractor_version`, `quality_score`).

---

## ADR-001: Frontend / Backend Boundary & iOS 26 `DropEvent` Mapping

### Context
The iOS 26 SwiftUI app consumes `[DropEvent]` through `protocol FlowTracerClient` ([DropEvent.swift](../../Paddock/Domain/DropEvent.swift#L90-L92)) and persists user state (`planned`, `collectedPosters`, `calendarEntries`, `team`, `appearance`) alongside serialized `editionData` inside SwiftData `@Model final class Garage` ([PaddockStore.swift](../../Paddock/Data/PaddockStore.swift#L6-L23)). Per [AGENTS.md](../../AGENTS.md), countdowns, dates, coordinates, and prices must render with `.fontDesign(.monospaced)` and `.monospacedDigit()`, `#E10600` is reserved for official F1 branding, and bundled sample data must never mix with live network caches.

### Decision

1. **Canonical Wire-to-Swift Projection:** A future `RemoteFlowTracerClient: FlowTracerClient` adapts `GET /v1/events` into iOS view/domain models using the deterministic mapping below:

| OpenAPI v1.1 `Event` Field | Swift `DropEvent` / UI Target | Mapping & Fallback Rules |
| --- | --- | --- |
| `id` (`uuid`) | `DropEvent.id: UUID` | Immutable canonical UUID across all revisions; anchors bookmarks, poster wall, and calendar entries. |
| `revision` (`integer >= 1`) | Remote cache metadata | Monotonic per-event version. Client replaces cached record only when `incoming.revision >= cached.revision`. |
| `kind` | `EventCategory` / umbrella header | `popup` -> `.popup`, `merch_drop` -> `.merchDrop`, `watch_party` -> `.watchParty`. `race_weekend` anchors linked satellite events via `parent_event_id`; unknown/future values render an explicit fallback badge rather than crashing decoding. |
| `team` (`12 constructors + f1_official`) | `TeamLivery` + brand badge | Maps `mercedes`, `ferrari`, `mclaren`, `redbull` directly; expanding `TeamLivery` in Phase 2 adds `aston_martin`, `alpine`, `williams`, `rb`, `haas`, `audi`, `cadillac`, and `f1_official` (`#E10600`). Null `team` falls back to neutral editorial chrome. |
| `title` | `DropEvent.title: String` | Dynamic Type headline outside poster artwork. |
| `location` | `DropEvent.location: String` | Defaults to `"地点待公布"` when `null`. |
| `booking_at` (`date-time \| null`) | `DropEvent.bookingStartTime: Date?` | Decoded from RFC 3339 instant with UTC offset. **Only non-null `booking_at` activates `DropClock` countdown**; date-only events set `nil` and render `"放号待公布"`. |
| `booking_channel` | `DropEvent.bookingChannel: String` | Defaults to `"预约渠道待公布"` when `null`. |
| `announced_at` (`date-time \| null`) | `DropEvent.announcedAt: Date` | Anchors `progress(at:)`; falls back to `sources[0].observed_at` when publisher announcement time is absent. |
| `time_zone` (`IANA TZDB \| null`) | `DropEvent.timeZoneID: String` | Validated IANA identifier (e.g. `Asia/Shanghai`, `Europe/Rome`, `Asia/Dubai`); falls back to `"GMT"` (`DropEvent.timeZone`). |
| `start_date`, `end_date`, `starts_at`, `ends_at` | Detail schedule rows | Local civil dates (`YYYY-MM-DD`) and optional exact occurrence instants rendered in venue `timeZone` using monospaced digits. |
| `poster_url` (`https:// \| null`) | `DropEvent.posterURL: String` | Live API permits **only `https://`** approved media URLs. `asset://` URLs remain strictly confined to `MockFlowTracerClient`. Null triggers typographic fallback cover. |
| `accent_hex` (`6-hex \| null`) | `DropEvent.accentHex: String` | Drives detail `MeshGradient` palette (`#E10600` for `f1_official`, or team hex fallback). |
| `summary`, `cover_title`, `edition` | `summary`, `coverTitle`, `edition` | Editorial copy and fixed poster display lettering. |
| `coordinates` (`{latitude, longitude}`) | Detail map/coordinate row | Optional WGS84 pair (`[-90,90]`, `[-180,180]`) formatted with `.fontDesign(.monospaced)` + `.monospacedDigit()`. |
| `pricing` (`{amount_min, amount_max, currency, display_label}`) | Detail pricing badge | Optional ISO-4217 range and label formatted with `.fontDesign(.monospaced)` + `.monospacedDigit()`. |
| `parent_event_id` (`uuid \| null`) | Weekend grouping | Links city popups, drops, and watch parties to their parent `race_weekend` UUID. |
| `lifecycle` | Status pill / itinerary state | `scheduled`, `postponed`, `cancelled`, `completed` remain addressable in `/v1/events` so saved bookmarks never silently vanish. |

2. **Pagination, ETag Caching & Atomic Refresh:**
   - `GET /v1/events` orders deterministically by ascending `event.id` (`uuid`). Cursors encode `(contract_version, last_emitted_uuid)`.
   - Responses emit strong `ETag` headers derived from `(event_id, revision)` tuples; clients send `If-None-Match` (`304 Not Modified`) or `?updated_since=<RFC3339>` for low-bandwidth delta checks.
   - During a full refresh, the iOS client collects all pages in memory, deduplicates by `id` keeping the highest `revision`, and swaps the persisted cache atomically. Any network or decoding failure retains the previous complete edition.

3. **Strict Mock vs. Live SwiftData Namespace Isolation:**
   - `PaddockStore` currently queries `Garage` with `key == "reader"` for the bundled mock edition (`764E2901-D46A-4B48-95D2-7E8B2DB10001..0004`).
   - When remote reads are enabled in a later sprint, live network state **must** use a separate `@Attribute(.unique) var key` namespace (`"reader.live.v1"`), preventing mock UUIDs or `asset://` URLs from contaminating live bookmarks, poster walls, or calendar exports.

---

## ADR-002: External Intelligence Ingestion API & FlowTracer Producer Bridge

### Context
FlowTracer (`D:\FlowTracer`) already implements governed web/RSS acquisition, static HTML extraction via Scrapling 0.4.15 (`app.adapters.acquisition.static_scrapling.observe_html`), and ACQ-1F version evidence (`SourceArtifact`, `AcquisitionSnapshot`, `ChangeEvent` in `backend/app/models/evidence.py`, and `RawItem` in `backend/app/models/raw_item.py`). However:
- FlowTracer's `ARCHITECTURE.toml` freezes `backend/openapi/flowtracer-alpha-v0.1.json` and Alembic head `20260830_0004` (`api_drift = "forbidden"`, `database_drift = "forbidden"`).
- FlowTracer's `acquisition_router.select_candidates` currently fails closed on `SourceType.API` (`acquisition_no_backend`) and blocks dynamic browser execution (`BROWSER_DYNAMIC_ENABLED = False`, `acquisition_browser_not_admitted`) while WP-3 R3/R4/R5 gates remain open.

### Decision

```mermaid
flowchart LR
    subgraph FT["FlowTracer Producer Side"]
        S["Static HTML / RSS<br/>(Scrapling 0.4.15)"] --> SNAP["AcquisitionSnapshot + RawItem"]
        J["Official JSON Feed<br/>(External API Producer)"] --> DOM["paddock_event_radar.py<br/>(Pure Domain Policy)"]
        SNAP --> DOM
    end
    subgraph PAD["Paddock Event Radar Service (paddock_v1_1)"]
        DOM -- "POST /v1/observations<br/>Bearer sourceToken + Idempotency-Key" --> OBS[("observation<br/>(immutable)")]
        OBS --> RES["Entity Resolver &<br/>Authority Precedence"]
        RES -- "applied" --> REV[("event + event_revision<br/>(append-only)")]
        RES -- "needs_review" --> TASK[("resolution_review_task")]
    end
    REV -- "GET /v1/events + ETag" --> IOS["Paddock iOS 26<br/>FlowTracerClient"]
```

1. **Source-Scoped Bearer Authentication & Host Policy:**
   - `POST /v1/observations` and `GET /v1/observations/{observation_id}` require `Authorization: Bearer <sourceToken>`.
   - Each credential maps to permitted `source_id` entries in `paddock_v1_1.source` where `enabled = true`.
   - Ingress validates `source_url` scheme (`https://` only) and checks `hostname` against `source.allowed_hosts`. The ingestion API **never** performs outbound HTTP fetches during `POST /v1/observations`; producers retain raw bytes and supply `body_sha256`.

2. **Transactional Idempotency Fencing (`Idempotency-Key` + `request_sha256`):**
   - Producers supply a deterministic `Idempotency-Key` header (`ft-<sha256[:32]>` seeded from `(source_id, external_key, flowtracer_snapshot_id || body_sha256)`).
   - Ingress computes `request_sha256` over canonical UTF-8 JSON and inserts into `paddock_v1_1.observation` under `UNIQUE (source_id, idempotency_key)` before returning `202 Accepted`.
   - Exact retries (`same key + same request_sha256`) return `202` with the existing `Receipt`. Reusing a key with a mutated payload returns `409 Conflict`.
   - Database triggers (`enforce_observation_immutability`) forbid `DELETE` and forbid `UPDATE` on all ingested evidence columns (`SQLSTATE '55000'`), allowing updates only to resolution disposition columns (`state`, `event_id`, `decided_by`, `decided_at`, `decision_note`).

3. **FlowTracer ACQ-1F Bridge Without Schema Drift:**
   - Pure domain translation lives in `backend/app/domains/paddock_event_radar.py` (`build_paddock_observation_payload`), importing zero ORM/HTTP libraries in strict compliance with `ARCHITECTURE.toml` (`domain_policy`).
   - Optional provenance columns (`flowtracer_snapshot_id`, `flowtracer_raw_item_id`, `extractor_version`, `quality_score`) preserve end-to-end auditability back to FlowTracer's `acquisition_snapshots` and `raw_items` tables without coupling Paddock's `paddock_v1_1` schema to FlowTracer's internal PostgreSQL database.
   - JSON calendar APIs (such as Jolpica/Ergast) use an external authorized API producer until an admitted JSON/API backend is added to FlowTracer; JS-gated targets (`wp3_dynamic_candidate`) stay disabled for automated browser scraping until WP-3 closes R3, R4, and R5.

---

## ADR-003: Deterministic Entity Resolution & Authority Precedence

### Context
F1 race weekends, constructor popups, merch drops, and fan watch parties are announced by heterogeneous publishers across 5 authority tiers. Naive title or weekend matching causes catastrophic false merges (for example, merging an F1 Arcade London watch party into an F1 Arcade Birmingham watch party, or merging a Ferrari Monza fan village into the FIA Italian Grand Prix `race_weekend`).

### Decision

Entity resolution executes in four deterministic stages (implemented in `paddock_event_radar.py` via `build_canonical_external_key`, `select_candidate_shortlist`, `effective_authority_rank`, and `resolve_observation`):

#### Stage 1 — Canonical Per-Source Key & Exact Alias Lookup
- Race weekends normalize to `f1-{season}-{meeting_slug}` (e.g., `f1-2026-abu-dhabi`).
- Satellite events normalize to `{organizer_or_team}-{season}-{locality_slug}-{kind_slug}[-{occurrence_tag}]` (e.g., `f1-arcade-2026-london-watch-party-abu-dhabi-gp` vs. `f1-arcade-2026-birmingham-watch-party-abu-dhabi-gp`).
- Resolver checks `event_alias (source_id, external_key)` first. An exact alias hit binds deterministically to its `event_id`.

#### Stage 2 — Candidate Blocking (Unseen Alias)
When `(source_id, external_key)` has no existing alias, `select_candidate_shortlist` filters published events using strict non-merging invariants:
1. **Exact `kind` equality:** `watch_party`, `popup`, `merch_drop`, and `race_weekend` never shortlist across kinds.
2. **Parent compatibility:** If both specify `parent_event_id`, they must reference the same `race_weekend` UUID.
3. **Constructor compatibility:** If both specify `team`, `team` must match.
4. **Normalized locality match:** `normalize_place_token(location, edition)` must agree when both supply locality tokens (keeping London, Birmingham, Shanghai Jing'an, and Shanghai Bund distinct).
5. **Local date window compatibility:** Civil date ranges `[start_date, end_date]` must overlap or fall within `max_date_gap_days = 3` (to catch unaliased schedule shifts). Date-less early announcements block only on matching `edition`.

#### Stage 3 — Kind-Scoped Source Authority Precedence
Authority depends on **what kind of event is being asserted**:

| Event Kind | Precedence Order (Highest -> Lowest) | Rationale |
| --- | --- | --- |
| `race_weekend` | **Tier 1 FIA** > **Tier 2 Formula 1 / Jolpica** > **Tier 3 Circuit** > **Tier 4 Team** > **Tier 5 Venue/Retailer** | FIA World Motor Sport Council ratifies championship calendar dates and official status; F1 supplies commercial session times. |
| `popup`, `merch_drop` | **Tier 4 Constructor/Team** > **Tier 3 Circuit** > **Tier 2 Formula 1** > **Tier 5 Venue/Retailer** > **Tier 1 FIA** | Constructor teams (Mercedes, Ferrari, McLaren, Red Bull) are first-party authorities for their own popups and capsule drops. |
| `watch_party`, `other` | **Tier 5 Fan Venue/Retailer** > **Tier 3 Circuit** > **Tier 4 Team** > **Tier 2 Formula 1** > **Tier 1 FIA** | Local host venues (e.g., F1 Arcade, Monza Fan Village) own local doors-open, booking windows, and ticket pricing. |

#### Stage 4 — Disposition & Conflict Routing (`needs_review`)
- **Unseen alias + empty shortlist + authoritative first-party source:** Mint canonical `event`, bind `event_alias`, publish `event_revision = 1` (`state = 'applied'`).
- **Unseen alias + non-empty shortlist:** Never auto-merge across publishers or unaliased date shifts. Route to `state = 'needs_review'` and open a `resolution_review_task` with `conflict_code = 'cross_publisher_match'` (different source) or `'date_shift_without_alias'` (same source changed its slug).
- **Unseen alias + non-first-party / rumor source:** Route to `needs_review` (`conflict_code = 'unverified_secondary_source'`).
- **Known alias + lower-authority schedule/lifecycle contradiction:** Route to `needs_review` (`conflict_code = 'authority_contradiction'`). Higher-authority confirmed dates cannot be overwritten by lower-tier listings.
- **Known alias + older retrieval (`observed_at < primary_observed_at`):** Record as `applied` (`attach_supporting_only`) in `supporting_observation` without incrementing `current_revision`.
- **Known alias + identical public facts:** Record as `applied` (`noop_unchanged`) without inflating `current_revision`.
- **Known alias + valid newer update:** Insert `event_revision (revision = current_revision + 1)`, carry forward `supporting_observation` rows, and advance `event.current_revision` inside one serializable/locked transaction (`pg_advisory_xact_lock` on blocking key + `SELECT ... FOR UPDATE` on `event`).

---

## ADR-004: Event Lifecycle State Machine & Fetch-Failure Isolation

### Context
Real-world F1 events undergo schedule amendments, weather/promoter postponements, cancellations, and completion. Simultaneously, web scraping routinely encounters HTTP `403`/`429`, expired promotional landing pages (`404`), `robots.txt` blocks, or unadmitted JS shells (`acquisition_browser_not_admitted`). Treating missing or blocked pages as event cancellations would corrupt user itineraries.

### Decision

```mermaid
stateDiagram-v2
    [*] --> scheduled : First-party schedule accepted (rev 1)
    scheduled --> scheduled : Confirmed date, venue, booking, or editorial update (rev + 1)
    scheduled --> postponed : Explicit publisher postponement (clears obsolete times)
    postponed --> scheduled : Confirmed replacement dates published (rev + 1)
    scheduled --> cancelled : Explicit publisher cancellation notice
    postponed --> cancelled : Explicit publisher cancellation notice
    scheduled --> completed : Verified post-event completion
    cancelled --> scheduled : Reviewer override ONLY (needs_review by default)
    completed --> scheduled : Reviewer override ONLY (needs_review by default)
```

1. **Transition Rules (`evaluate_lifecycle_transition`):**
   - `scheduled -> postponed`: Preserves prior confirmed dates in `event_revision` history and sets `clear_occurrence_times = true` when no replacement dates are supplied, causing iOS to show postponement state rather than a stale countdown.
   - `postponed -> scheduled`: Requires confirmed replacement dates (`start_date` or `starts_at`); otherwise held in `needs_review` (`conflict_code = 'reschedule_missing_dates'`).
   - `cancelled` and `completed` are **terminal states** for automated ingestion. Any automated observation proposing to move a `cancelled` or `completed` event back to `scheduled` or `postponed` is blocked (`allowed = false`, `requires_review = true`, `conflict_code = 'terminal_lifecycle_reversal'`) until a human reviewer approves with an explicit audit reason.

2. **Strict Upstream Failure Isolation (`evaluate_upstream_failure`):**
   - Upstream signals in `UPSTREAM_FAILURE_SIGNALS` (`http_403`, `http_404`, `http_429`, `http_5xx`, `timeout`, `tls_error`, `robots_disallowed`, `anti_bot_challenge`, `js_shell_empty`, `acquisition_browser_not_admitted`, `acquisition_mode_unsupported`, `acquisition_no_backend`, `listing_absent`) **never** emit a `cancelled` or `postponed` revision.
   - Failed fetches are logged in FlowTracer `collection_runs` / `acquisition_attempts` and `source_acquisition_states` health metrics while the last published `event_revision` in Paddock remains intact.

---

## ADR-005: Sprint 002 `v1.1.0-rc1` Promotion, Non-Race Activity Taxonomy & Live iOS Projection

**Date:** 2026-12-01 · **Sprint:** 002 · **Status:** Accepted & Implemented in `backend/paddock_service/`

### Context
Sprint 002 transitions Paddock Event Radar from a design-only contract into a live FastAPI + PostgreSQL 16 service (`paddock` schema, Alembic `0001_paddock_v1_1`) ingesting real F1 non-race activities via FlowTracer static Scrapling 0.4.15 (`BROWSER_DYNAMIC_ENABLED = False` preserved) and serving them to the iOS 26 client without editing Astra's `Paddock/*.swift` files.

### Decision

1. **Contract Promotion to `1.1.0-rc1` & Backward Compatibility:**
   - [openapi-paddock-v1.1.yaml](../../contracts/openapi-paddock-v1.1.yaml) is promoted to `version: 1.1.0-rc1` and every HTTP response carries `X-API-Version: 1.1.0-rc1`.
   - All four v1.0 baseline endpoints (`GET /v1/events`, `GET /v1/events/{event_id}`, `POST /v1/observations`, `GET /v1/observations/{observation_id}`) remain 100% wire-compatible: `Facts` requires only `[kind, title]`, so v1.0 producers (`fiaCalendar` payload) validate cleanly while v1.1 producers supply enriched WP-5 metadata.

2. **WP-5 F1 Non-Race Activity Taxonomy & Mandatory 9-Field Provenance:**
   - Adds `ActivityCategory` enum covering all 7 WP-5 non-race priorities plus race/fallback categories: `driver_appearance`, `team_fan_event`, `sponsor_activation`, `popup_store`, `f1_exhibition`, `f1_arcade_event`, `themed_exhibition_collab`, `race_weekend`, and `other`.
   - When `activity_category` is omitted on ingress, the resolver deterministically derives a default from `kind` (`popup -> popup_store`, `watch_party -> f1_arcade_event` or `other`, `race_weekend -> race_weekend`, etc.) so published `Event` payloads always expose a non-null `activity_category`.
   - Adds `organizer` (WP-5 主办方), `booking_url` (`https://` direct booking link alongside descriptive `booking_channel`), and computed `last_verified_at` (`max(observed_at)` across applied supporting observations, WP-5 最后核验时间).
   - Extends `GET /v1/events` with filter parameters `kind`, `activity_category`, `lifecycle`, `team`, `organizer`, `parent_event_id`, `starts_after`, `starts_before`, `has_booking`, and `updated_since`, plus strong `ETag` / `If-None-Match` (`304 Not Modified`).

3. **Dual iOS Read Compatibility (`GET /v1/events` + `GET /v1/ios/drop-events`):**
   - Agent A's `HTTPFlowTracerClient` reads `GET /v1/events` (`WirePage` / `WireEvent`) with `ETag` caching and cursor pagination.
   - Simultaneously, `GET /v1/ios/drop-events` (`paddock_service/ios_projection.py` & `paddock_event_radar.project_to_ios_drop_event`) emits a direct JSON array matching `DropEvent.swift` `Codable` properties verbatim (`id`, `title`, safe 4-case `team` `{mercedes, ferrari, mclaren, redbull}`, safe 3-case `category` `{popup, merchDrop, watchParty}`, whole-second UTC ISO-8601 timestamps for `JSONDecoder.DateDecodingStrategy.iso8601`, `bookingChannel` preferring `booking_url` so `DropEvent.bookingURL` activates native link actions, plus `revision`, `publishedLifecycle`, `startDate`, `endDate`, `startsAt`, `endsAt`, and `attributions`).

4. **Operational Health & Credential Isolation:**
   - Adds `GET /health/live` (process liveness) and `GET /health/ready` (verifies live PostgreSQL `SELECT 1`, `paddock.event` table presence, and Alembic head `0001_paddock_v1_1`, returning `503` on drift or DB outage).
   - Producer bearer tokens are never stored in plaintext; `paddock.source.token_sha256` stores only the lowercase SHA-256 hex digest, enforcing `401` on invalid/missing tokens, `403` on disabled sources or cross-source write attempts, and `404` on cross-source `GET /v1/observations/{observation_id}` lookups.

---

## Verification Evidence (Sprint 001 & Sprint 002 WP-1)

| Artifact | Verification Performed | Result |
| --- | --- | --- |
| [openapi-paddock-v1.1.yaml](../../contracts/openapi-paddock-v1.1.yaml) (`1.1.0-rc1`) | YAML parse + `$ref` resolution + 100% route/parameter/schema parity check against `backend/paddock_service/{api.py, schemas.py}` and v1.0 [openapi.yaml](../../contracts/openapi.yaml) | **PASS** (9 paths including `/health/live`, `/health/ready`, `/v1/ios/drop-events`, 100% v1.0 wire-compatible) |
| [paddock-schema-v1.1.sql](../../contracts/paddock-schema-v1.1.sql), [check_paddock_v1_1.sql](../../contracts/check_paddock_v1_1.sql), & `backend/alembic/versions/0001_paddock_v1_1.py` | PostgreSQL 16 live `upgrade head -> downgrade base -> upgrade head` + immutability & append-only triggers (`SQLSTATE '55000'`) | **PASS** (verified against live PostgreSQL 16.15) |
| `backend/app/domains/paddock_event_radar.py` & `backend/tests/test_paddock_event_radar.py` (`D:\FlowTracer-wt\paddock-sprint-001`, branch `feat/paddock-event-radar-v1` rebased onto `origin/main@81b470f5`) | `pytest tests/test_paddock_event_radar.py -o addopts=""`, `python -m architecture_gate check --repo-root D:\FlowTracer-wt\paddock-sprint-001`, `ruff check`, `mypy --strict` | **PASS** (`p0_total=0, introduced=0`, `ruff: 0 errors`, `mypy --strict: 0 issues`) |
