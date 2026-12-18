# FlowTracer acquisition audit

**2026-12-01 · Agent B · Sprint 001.** FlowTracer can fetch RSS and static pages and parse HTML with Scrapling 0.4.15. Its product worker refuses dynamic acquisition. An isolated historical experiment rendered a JavaScript fixture. The application interception, resource and queue acceptance gates remain open. The first Paddock F1 acquisition has a separate evidence record. [F1 source registry and capture](sources/README.md)

## Which code was audited

| Checkout or reference | Evidence on the audit date |
| --- | --- |
| Paddock shared workspace | Inspected the existing Swift source, store, README, design instructions and Git status before editing. Initial branch `codex/monochrome-appearance`, commit `1b777fa`. Existing untracked Windows preview and simulator artifacts belong to the original workspace. Sprint work continued on `codex/sprint-001`. |
| FlowTracer GitHub `main` | GitHub returned `81b470f5beaa1733f380790f0383ddba7a35bd00`, matching the local `origin/main`. The local branch named `main` still points to `76e86c3`. [Public baseline](https://github.com/lucaschang2021/FlowTracer/commit/81b470f5beaa1733f380790f0383ddba7a35bd00) |
| `D:\FlowTracer` | Current checkout `feat/vercel-zero-card@7c5c043`, four commits ahead of its tracking branch. It contains an edited control document and untracked prior work. The static adapter, router, worker acquisition task, lock, Dockerfile and SaaS Compose files compared equal between this HEAD and GitHub main. |
| `D:\FlowTracer-wt\integration` | `feat/int-001@4d489f7` with pre-existing local changes. Its backend Python environment supplied the dependencies for the offline checks below. |
| `D:\FlowTracer-wt\backend` | `feat/acq1-r3-composite-offline@eaa4c74` with modified and untracked research assets. The tracked `backend/experiments/browser-r3/composite_v1/README.md` describes the offline harness, synthetic inputs and remaining host dependencies. |
| `C:\Users\liuj\.codex\worktrees\wp3-r3-policy\FlowTracer` | `fix/wp3-final-closure-sprint@c338fbb`. Four staged files cover worker, process, authority and tests. Additional execution-boundary and experiment evidence files are untracked. |
| `C:\Users\liuj\.codex\worktrees\wp3-scrapling-research\FlowTracer` | `feat/wp3-scrapling-failclosed@fc180a1`. An untracked disabled adapter, offline enforcement model, tests and the draft `docs/79-WP3-FAILCLOSED-INTERNAL-CONTRACT.md` sit alongside modified governance docs. The adapter raises `acquisition_browser_not_admitted` for every request. |

## Dependency and routing checks

The product pins `scrapling==0.4.15` in both the manifest and the lock. The experiment separately pins `scrapling[fetchers]==0.4.15`, Playwright 1.62.0 and Patchright 1.62.3. The R2C experimental image checks for Chromium revision 1234. [Product requirements](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/backend/pyproject.toml) · [Experimental requirements](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/backend/experiments/browser-r1c/pyproject.toml)

I queried `importlib.metadata` using each project interpreter with `-I -B`. These observations apply to the named Windows environments. The installed packages in the running cloud services were outside this audit.

| Backend virtual environment | Python | Scrapling | Playwright / Patchright |
| --- | --- | --- | --- |
| `D:\FlowTracer\backend\.venv` | 3.13.7 | Absent | Both absent |
| `D:\FlowTracer-wt\backend\backend\.venv` | 3.13.7 | 0.4.15 | Both absent |
| `D:\FlowTracer-wt\integration\backend\.venv` | 3.13.7 | 0.4.15 | Both absent |

Neither named WP-3 research checkout had a `backend/.venv/Scripts/python.exe`. The app worker maps the route named `scrapling_http` to the same policy-aware native transport used for its first HTTP stage. The extraction layer then calls Scrapling's `Selector` on fetched bytes. [Worker composition](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/backend/app/tasks/acquisition.py) · [Static parser](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/backend/app/adapters/acquisition/static_scrapling.py)

I ran the following checks in memory against `D:\FlowTracer\backend` using the integration interpreter. Each router row called `app.services.acquisition_router.select_candidates` directly. No browser, database, network transport or worker was started for these checks.

| Input | Observed result |
| --- | --- |
| Static HTML bytes with an article heading and body, `SourceFamily.EVENT`, passed to `observe_html` | Returned title `Calendar fixture` and the expected body text using installed Scrapling 0.4.15. |
| RSS, auto, browser disallowed | `rss` |
| URL, auto, browser disallowed, static retry permitted | `native_http` followed by `scrapling_http` |
| API source, auto | `acquisition_no_backend` |
| URL, dynamic or advanced | `acquisition_mode_unsupported` for each mode |
| URL, auto, browser requested | `acquisition_browser_not_admitted`. Module value of `BROWSER_DYNAMIC_ENABLED` was `False`. |

## WP-3 evidence

1. The committed R2C-A4 receipt records an isolated DynamicFetcher rendering `dynamic-rendered` as UID 10001 with no terminal browser processes. This establishes a historical runtime for the locked experimental fixture. [R2C-A4 receipt](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/backend/experiments/browser-r2c/evidence/r2c-a4/browser-result.json)
2. The main-branch capability manifest marks browser routing disabled, R3 blocked and R4/R5 unadmitted. It references a separate branch named `feat/acq1-r3-fail-closed-offline` that did not resolve in the local refs. The inspected worktrees above have independent Git identities. [Capability manifest](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/docs/68-ACQ1-CAPABILITY-MANIFEST.md)
3. The closure worktree's untracked `backend/experiments/browser-r3/final_closure_v1/evidence/final-composite-20261003-01/REPORT.md` records **WP3_BLOCKED, R3 FAIL, R4 BLOCKED, R5 BLOCKED**. It reports process cleanup, OOM controls and 14 ordinary task probes during renderer load. It also records unresolved policy coverage, diagnostic resource results and 11 P1 plus two P2 architecture findings. This sprint read the report and its checkpoint. Its tests and container measurements were performed by that earlier experiment. Report SHA-256 `76348fd4bcb81b46190818bbeba96ae8f456975541bea2843eac7154ec2eb6c3`.

## Paddock integration

FlowTracer already models `SourceArtifact`, `AcquisitionSnapshot` and `RawItem`. An authorized future producer can map source observations into Paddock and retain the original evidence reference. `SourceFamily.EVENT` classifies a source. It does not assign an event identity, booking time or publication status. A future producer must explicitly extract those facts. A source JSON feed needs its own admitted reader or an external authorized producer because the FlowTracer API-source route currently refuses collection. [Change tracking contract](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/docs/63-ACQ1-WP6-CHANGE-CONTRACT.md)

The inspected FlowTracer schema exposes `/api/v1/sources/{source_id}/collect`, collection run items and per-source changes. Paddock's proposed ingestion and published-event reads use a separate API. Agent B reviewed the design against the existing `FlowTracerClient.events()` seam. Producers need scoped credentials and immutable source evidence. The iOS consumer needs stable event UUIDs and a distinct optional booking instant. Sprint 001 leaves the app on its bundled edition. [FlowTracer OpenAPI](https://github.com/lucaschang2021/FlowTracer/blob/81b470f5beaa1733f380790f0383ddba7a35bd00/backend/openapi/flowtracer-alpha-v0.1.json)
