# Paddock Event Radar Backend Service (`v1.1.0-rc1`)

Real FastAPI + SQLAlchemy 2.0 Async + PostgreSQL 16 + Alembic backend service for **Paddock Sprint 002** (WP-2, WP-3, WP-4), aligned with [`contracts/openapi-paddock-v1.1.yaml`](../contracts/openapi-paddock-v1.1.yaml) and [`Paddock/Domain/DropEvent.swift`](../Paddock/Domain/DropEvent.swift).

## Architecture Highlights

- **PostgreSQL 16 Persistence (`paddock` schema, Alembic `0001_paddock_v1_1`)**:
  - `source`: 5-tier F1 intelligence source registry with JSONB `allowed_hosts` and SHA-256 hashed producer tokens (`token_sha256` — zero plaintext credentials stored).
  - `observation`: Immutable evidence ledger (`UNIQUE(source_id, idempotency_key)`) guarded by PL/pgSQL trigger `observation_immutability_trg` (`SQLSTATE '55000'`).
  - `event` & `event_revision`: Canonical event UUID identity (`DEFERRABLE INITIALLY DEFERRED` pointer `event_current_revision_fk`) + append-only revision ledger guarded by `event_revision_append_only_trg` (`SQLSTATE '55000'`).
  - `event_alias`, `supporting_observation`, `resolution_review_task`, and `source_fetch_failure`.
- **4-Stage Deterministic Event Intelligence (`paddock_service/intelligence.py`)**:
  1. Exact `(source_id, external_key)` alias lookup — unchanged observations attach to `supporting_observation` and advance `last_verified_at` without bumping `revision`; updated facts publish `revision + 1` preserving history.
  2. Cross-platform merge of the same real event — links new `(source_id, external_key)` alias, arbitrates fields by 5-tier kind/category authority, or routes ambiguous conflicts to `resolution_review_task` (`needs_review`).
  3. Distinct-location separation — cities/venues such as London vs. Madrid or F1 Arcade London vs. Birmingham resolve to separate canonical `event_id`s.
  4. Lifecycle state machine (`scheduled`, `postponed`, `cancelled`, `completed`) + `record_source_fetch_failure` proving upstream HTTP/robots/scrape errors never cancel or alter published events.
- **Native iOS 26 Compatibility**:
  - `GET /v1/events` & `GET /v1/events/{event_id}` work out-of-the-box with `HTTPFlowTracerClient.swift` (cursor pagination + strong `ETag` / `If-None-Match` `304`).
  - `GET /v1/ios/drop-events` emits verbatim `DropEvent.swift` `Codable` JSON (`JSONDecoder` `.iso8601` whole-second UTC timestamps).

## Environment Configuration (Zero Secrets in Git)

Set `PADDOCK_DATABASE_URL` via environment variables (never commit `.env` or credentials):

```powershell
$env:PADDOCK_DATABASE_URL = "postgresql+asyncpg://<user>:<password>@127.0.0.1:55432/paddock_staging"
alembic upgrade head
uvicorn paddock_service.main:get_default_asgi_app --factory --host 127.0.0.1 --port 8010
```

## Quality Gates

```powershell
pytest
ruff check paddock_service alembic tests
mypy --strict paddock_service
```
