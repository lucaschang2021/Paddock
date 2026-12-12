# Paddock Event Radar Backend Service

This branch targets the v1.2 HTTP API at migration `0003_producer_tokens`. The
Sprint 002 overview below describes the original baseline. See the
[cross-stack audit](../docs/backend/FULL_STACK_AUDIT_2026-12-12.md) for the
current boundaries between this local backend, the iOS branch and production.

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

Run in this directory with the `dev` dependencies. Provision **two disposable
PostgreSQL 16 databases** under a test-only role. The first suite truncates
tables and runs Alembic downgrades. The second provisions temporary source
credentials for retained captures. Never point either at a shared service.
Database tests require an explicit `PADDOCK_TEST_DATABASE_URL` ending in
`_test`, without query parameters. The loopback replay requires exactly
`127.0.0.1` and database `paddock_staging_test`.

```powershell
$env:PADDOCK_TEST_DATABASE_URL = "postgresql://<test-role>:<password>@127.0.0.1:55432/paddock_test"
python -m pytest --ignore=tests/test_ios_staging_e2e.py
$env:PADDOCK_TEST_DATABASE_URL = "postgresql://<test-role>:<password>@127.0.0.1:55432/paddock_staging_test"
python -m scripts.run_local_readback
ruff check paddock_service alembic tests
mypy --strict paddock_service
```

To export just the Muse fixture, use the first database, set
`PADDOCK_EXPORT_REPLAY` to a new JSON file path and run
`python -m pytest tests/test_muse_readback.py::test_muse_to_public_reader`.
The export path must not already exist. Each new replay gets a
fresh event UUID. Compare the emitted facts and attribution before updating
the iOS test fixture. Only use `scripts/check_muse_publication.py` for a
genuine Instagram permalink and the matching producer's applied receipt.

## Read a reviewed Muse export locally

Keep all candidate, review and output files outside Git. With a disposable
test database as described above, start from a redacted standalone event file
with the stable Muse event ID. The review must refer to the same event and
post, with a separately checked public announcement, local first/last days
and an explicit choice of session-only or whole-event times. See
[the input models](scripts/prepare_muse_replay.py) and
[offline examples](tests/test_prepare_muse_replay.py). Unreviewed records
return exit code 2 before any HTTP call. Use a fresh output path on each run.

```powershell
python -m scripts.prepare_muse_replay $snapshot --review $review --output $candidate
if ($LASTEXITCODE -ne 0) { throw "No reviewed candidate was produced" }
$env:PADDOCK_REDACTED_CANDIDATE = $candidate
$env:PADDOCK_EXPORT_CANDIDATE = $export
try {
    python -m pytest tests/test_muse_readback.py::test_local_muse_export
} finally {
    Remove-Item Env:PADDOCK_REDACTED_CANDIDATE,Env:PADDOCK_EXPORT_CANDIDATE
}
```

The replay uses a temporary loopback server and its own source identity. It
does not acknowledge an outbox row, verify a production envelope or authorize
publishing anything to the shared installation.
