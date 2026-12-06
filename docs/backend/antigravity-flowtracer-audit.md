# FlowTracer Infrastructure & Acquisition Audit (Antigravity Agent B)

**Audit Date:** 2026-12-01 · **Sprint:** Paddock Sprint 001 · **Auditor:** Antigravity Swarm (`@ft-wp3-auditor`, Agent B Slice 1)

> [!IMPORTANT]
> **Executive Verdict (Production vs. Experimental Honesty):**
> 1. **Static & Feed Acquisition (`rss`, `native_http`, `scrapling_http`) — ADMITTED IN FLOWTRACER ALPHA v0.1:** FlowTracer's production router and worker pipeline fetch RSS/Atom feeds and static HTML over policy-enforced HTTP/HTTPS (`SafeFetcher`) and parse HTML deterministically with **Scrapling `0.4.15`** (`scrapling.parser.Selector`).
> 2. **Dynamic Browser Acquisition (`WP-3`) — DISABLED & FAIL-CLOSED IN PRODUCTION (`R3 FAIL`, `R4 BLOCKED`, `R5 BLOCKED`):** `BROWSER_DYNAMIC_ENABLED` is hard-coded to `False` in [`acquisition_router.py`](file:///D:/FlowTracer/backend/app/services/acquisition_router.py#L28). Product virtual environments omit `playwright`, `patchright`, and `camoufox`. Any `dynamic`/`advanced` mode or `allow_browser=True` request fails closed immediately (`acquisition_mode_unsupported` / `acquisition_browser_not_admitted`).
> 3. **Synthetic Harness != Runtime Acceptance:** Offline R3 composite tests (`33/33 OK` in `D:\FlowTracer-wt\backend`) execute exclusively against synthetic fixtures (`SYNTHETIC_ACCEPTED_NOT_R3_PASS`) and unconditionally refuse real browser launch (`launch_real()` / `host_session()`). Paddock Sprint 001 therefore relies exclusively on static/official HTTPS sources and local mock fixtures—not WP-3 dynamic rendering.

---

## 1. Audited Checkouts, Branches & Git Topology

All inspections were performed strictly read-only (`git --no-optional-locks`) without mutating tracked files, staging indexes, or branch pointers in `D:\FlowTracer` or any linked worktree.

| Checkout / Reference | Branch & Exact Commit SHA | Working-Tree & Governance State |
| --- | --- | --- |
| **GitHub / Remote Baseline** | `origin/main` → `81b470f5beaa1733f380790f0383ddba7a35bd00` (local `main` ref still at `76e86c375cb769bc3716614d8d3f1cb470e4955f`) | Merged Static/Native ACQ-1 + FE-G1..G4 baseline. Browser capability manifest [`68-ACQ1-CAPABILITY-MANIFEST.md`](file:///D:/FlowTracer/docs/68-ACQ1-CAPABILITY-MANIFEST.md) marks WP-3 disabled. |
| **Root Control Checkout** (`D:\FlowTracer`) | `feat/vercel-zero-card` → `7c5c0434e1b9cf992870b899861755a3d63804cc` (`7c5c043`), 4 commits ahead of `origin/feat/vercel-zero-card@30325d42129b9546b93e65c37c94cb75246c3ba0` | Pre-existing unstaged edit `M docs/CURRENT-GATE.md` (WeChat scan-bind `24be177` local re-verification notes) plus untracked `.r3-control/`, `FlowTracer-prefrontend-c04142f.zip`, and `_acq1_delivery_review/`. Left untouched. |
| **Backend Worktree** (`D:\FlowTracer-wt\backend`) | `feat/acq1-r3-composite-offline` → `eaa4c74` (`fix(browser): fail closed across swallowed callbacks`, parents `301f29f`, `a398068`) | Houses the 33-test LF-normalized offline R3 composite harness (`backend/experiments/browser-r3/composite_v1/`) and a populated Python 3.13.7 `.venv` with `scrapling==0.4.15`. |
| **Integration Worktree** (`D:\FlowTracer-wt\integration`) | `feat/int-001` → `4d489f70823ea26d119301cc20e4a7a22f62528d` (`4d489f7`) | Pre-frontend/integration branch with an identical Python 3.13.7 `.venv` (`scrapling==0.4.15`). |
| **WP-3 Closure Policy Worktree** (`C:\Users\liuj\.codex\worktrees\wp3-r3-policy\FlowTracer`) | `fix/wp3-final-closure-sprint` → `c338fbb24de13da6ce379888ef45e2c82ade7b45` (`c338fbb`, PR #86 merge) | Contains untracked final closure sprint evidence [`REPORT.md`](file:///C:/Users/liuj/.codex/worktrees/wp3-r3-policy/FlowTracer/backend/experiments/browser-r3/final_closure_v1/evidence/final-composite-20261003-01/REPORT.md) (`SHA-256: 76348fd4bcb81b46190818bbeba96ae8f456975541bea2843eac7154ec2eb6c3`), recording **`WP3_BLOCKED` (`R3=FAIL; R4=BLOCKED; R5=BLOCKED`)**. No local `.venv`. |
| **WP-3 Scrapling Fail-Closed Worktree** (`C:\Users\liuj\.codex\worktrees\wp3-scrapling-research\FlowTracer`) | `feat/wp3-scrapling-failclosed` → `fc180a1d2eba32935fba6ee6c128f9b2d7015574` (`fc180a1`) | Contains draft [`79-WP3-FAILCLOSED-INTERNAL-CONTRACT.md`](file:///C:/Users/liuj/.codex/worktrees/wp3-scrapling-research/FlowTracer/docs/79-WP3-FAILCLOSED-INTERNAL-CONTRACT.md) (ADR-042 candidate), offline state machine `domains/browser_enforcement.py`, and disabled `adapters/acquisition/dynamic_scrapling.py` raising `acquisition_browser_not_admitted` unconditionally. No local `.venv`. |
| **Other Linked Worktrees** | `D:\FlowTracer-wt\github` (`codex/r3-host-h1-offline@7f4a108`), `D:\FlowTracer-wt\frontend` (`feat/fe-001-g1@24e2ebd`), `D:\FlowTracer-wt\cinematic` (`feat/cinematic-workspace@6462072`), `wp4-static-native-router` (`@d4c1d50`), `v01-static-scope-rebaseline` (`@25b9155`) | Auxiliary feature/governance worktrees enumerated via `git -C D:\FlowTracer worktree list`. |

---

## 2. Python Virtual Environment & Dependency Inventory

Product dependencies in [`backend/pyproject.toml`](file:///D:/FlowTracer/backend/pyproject.toml#L7-L25) pin `scrapling==0.4.15` (base HTML parser without the `[fetchers]` extra) alongside `httpx>=0.28,<1`, `celery[redis]>=5.5,<6`, `fastapi>=0.116,<1`, and `sqlalchemy[asyncio]>=2.0,<3`. Browser automation packages (`scrapling[fetchers]==0.4.15`, `playwright==1.62.0`, `patchright==1.62.3`) are isolated exclusively inside experimental manifests (`backend/experiments/browser-r1c/pyproject.toml`).

Each checkout's interpreter was queried directly with `-I -B` via `importlib.metadata`:

| Environment Path | Exists | Python | `scrapling` | `httpx` | `lxml` | `cssselect` | `playwright` / `patchright` / `camoufox` | `pip` | `celery` / `fastapi` / `sqlalchemy` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `D:\FlowTracer\backend\.venv` | Yes | `3.13.7` | **Absent** | `0.28.1` | **Absent** | **Absent** | **All Absent** | **Absent** | `5.6.3` / `0.141.1` / `2.0.52` |
| `D:\FlowTracer-wt\backend\backend\.venv` | Yes | `3.13.7` | **`0.4.15`** | `0.28.1` | `6.1.2` | `1.5.0` | **All Absent** | **Absent** | `5.6.3` / `0.141.1` / `2.0.52` |
| `D:\FlowTracer-wt\integration\backend\.venv` | Yes | `3.13.7` | **`0.4.15`** | `0.28.1` | `6.1.2` | `1.5.0` | **All Absent** | **Absent** | `5.6.3` / `0.141.1` / `2.0.52` |
| `...\wp3-r3-policy\FlowTracer\backend\.venv` | **No** | — | — | — | — | — | — | — | — |
| `...\wp3-scrapling-research\FlowTracer\backend\.venv` | **No** | — | — | — | — | — | — | — | — |

Dev tooling in the populated worktree venvs (`D:\FlowTracer-wt\backend\backend\.venv`) matches `uv.lock`: `ruff==0.16.4`, `mypy==1.20.2`, `pytest==9.1.1`, `pydantic==2.13.4`.

---

## 3. Empirical Verification of Static Parsing, Fail-Closed Routing & Architecture Gate

All runtime checks below were executed in-sandbox using `D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe -B` against `D:\FlowTracer\backend` (`PYTHONPATH=D:\FlowTracer\backend`).

### 3.1 Scrapling `0.4.15` Static Extraction (`observe_html`)

- **Code Path:** [`static_scrapling.py`](file:///D:/FlowTracer/backend/app/adapters/acquisition/static_scrapling.py#L318-L493) runs `_BoundedPreflight` (`HTMLParser`) to enforce hard DOM bounds (`MAX_ELEMENTS = 50_000`, `MAX_DEPTH = 128`, `MAX_ATTRIBUTE_BYTES = 2 MiB`, `MAX_EVIDENCE_BYTES = 16 KiB`, `MAX_LINKS = 128`) before instantiating `scrapling.parser.Selector`.
- **Worker Transport Wiring:** In [`app/tasks/acquisition.py`](file:///D:/FlowTracer/backend/app/tasks/acquisition.py#L46-L62), `collect_source` wires `BackendName.RSS`, `BackendName.NATIVE_HTTP`, and `BackendName.SCRAPLING_HTTP` to `NativeAcquisitionBackend(SafeFetcher())`, ensuring the controlled static-retry stage (`ADR-038`) still traverses FlowTracer's SSRF/DNS/redirect-checked `SafeFetcher` rather than Scrapling's raw network fetchers.
- **Empirical `SourceFamily.EVENT` Check:** Passing a 200 OK HTML fixture (`og:title`, `meta[name=author]`, `article:published_time`, `link[rel=canonical]`, `<nav>` noise, `<article>` body, and `<a href="/events/abu-dhabi?utm_source=test">`) to `observe_html(resp, SourceFamily.EVENT, "default")` returned:
  - `title`: `"FIA 2026 Abu Dhabi Grand Prix Calendar"` (`html.og_title`, confidence `1.0000`)
  - `author`: `"FIA Communications"` (`html.author_meta`, confidence `1.0000`)
  - `published_at`: `"2026-11-15T10:00:00Z"` (`html.published_meta`, confidence `1.0000`)
  - `canonical_url`: `"https://www.fia.com/events/fia-formula-one-world-championship/season-2026/2026-fia-formula-one-world-championship"`
  - `links`: `["https://www.fia.com/events/abu-dhabi"]` (query parameters stripped per `strip_query=True` at [`static_scrapling.py:455`](file:///D:/FlowTracer/backend/app/adapters/acquisition/static_scrapling.py#L455))
  - `metrics`: `meaningful_chars=126`, `visible_chars=140`, `navigation_chars=14` (`<nav>` excluded from `body_text`), `executable_script_count=0`
  - `quality_score`: `"0.7845"` (`quality_bucket="acceptable"`), `safe_metadata={"source_family": "event", "content_profile": "default", "extractor_version": "static-extractor-v1", "quality_version": "extraction-quality-v1"}`

### 3.2 Acquisition Router Fail-Closed Matrix (`select_candidates`)

Module constant verified empirically: `BROWSER_DYNAMIC_ENABLED == False` ([`acquisition_router.py:28`](file:///D:/FlowTracer/backend/app/services/acquisition_router.py#L28)). All browser and unsupported-backend errors belong to `SAFETY_TERMINAL_CODES` ([`acquisition_router.py:33-46`](file:///D:/FlowTracer/backend/app/services/acquisition_router.py#L33-L46)), which forbid fallback stages or retries.

| Test Case (`select_candidates`) | Observed Outcome | Stage Chain / Terminal Error Code |
| --- | --- | --- |
| `SourceType.RSS`, `mode=AUTO`, `allow_browser=False` | `tuple[RouteCandidate]` | `Stage 1: rss (rss_feed)` |
| `SourceType.URL`, `mode=AUTO`, `allow_browser=False`, `allow_static_retry=False` | `tuple[RouteCandidate]` | `Stage 1: native_http (native_static)` |
| `SourceType.URL`, `mode=AUTO`, `allow_browser=False`, `allow_static_retry=True` | `tuple[RouteCandidate]` | `Stage 1: native_http (native_static)` → `Stage 2: scrapling_http (static_retry)` |
| `SourceType.URL`, `mode=NATIVE`, `allow_browser=False`, `allow_static_retry=True` | `tuple[RouteCandidate]` | `Stage 1: native_http (native_static)` → `Stage 2: scrapling_http (static_retry)` |
| `SourceType.URL`, `mode=DYNAMIC`, `allow_browser=False` | Raises `CollectionError` | **`acquisition_mode_unsupported`** (`"Acquisition mode is not available in this worker"`) |
| `SourceType.URL`, `mode=ADVANCED`, `allow_browser=False` | Raises `CollectionError` | **`acquisition_mode_unsupported`** (`"Acquisition mode is not available in this worker"`) |
| `SourceType.URL`, `mode=AUTO`, `allow_browser=True` | Raises `CollectionError` | **`acquisition_browser_not_admitted`** (`"Browser acquisition is not admitted"`) |
| `SourceType.URL`, `mode=NATIVE`, `allow_browser=True` | Raises `CollectionError` | **`acquisition_browser_not_admitted`** (`"Browser acquisition is not admitted"`) |
| `SourceType.API`, `mode=AUTO`, `allow_browser=False` | Raises `CollectionError` | **`acquisition_no_backend`** (`"No acquisition backend is available for this source"`) |

### 3.3 Architecture Governance Gate (`architecture_gate`)

Command executed against [`ARCHITECTURE.toml`](file:///D:/FlowTracer/ARCHITECTURE.toml) (`contract_id = "flowtracer-architecture-governance-v1"`):

```powershell
$env:PYTHONPATH='D:\FlowTracer\backend'
D:\FlowTracer-wt\backend\backend\.venv\Scripts\python.exe -B -m architecture_gate check --repo-root D:\FlowTracer
```

Observed output (`exit code 0`):

```json
{"existing": 128, "introduced": 0, "p0_total": 0, "resolved": 29, "severity": {"P0": 0, "P1": 114, "P2": 14}, "status": "passed"}
```

### 3.4 Offline R3 Composite Suite (`test_composite.py`): LF Worktree Pass vs. Root CRLF Hash Failure

Running `backend/experiments/browser-r3/composite_v1/test_composite.py` across the two checkouts demonstrates both the byte-hash closure contract and why offline synthetic pass must never be conflated with WP-3 runtime readiness:

| Execution CWD & Checkout | Command Result | Root Cause & Governance Interpretation |
| --- | --- | --- |
| **`D:\FlowTracer-wt\backend`** (`feat/acq1-r3-composite-offline@eaa4c74`) | **`Ran 33 tests in 1.743s — OK` (`RC=0`)** | Working-tree files retain exact LF (`\n`) bytes matching `execution-inputs.json` Git blob SHA-1 and raw SHA-256 closures. **CRITICAL:** Per [`composite_v1/README.md`](file:///D:/FlowTracer-wt/backend/backend/experiments/browser-r3/composite_v1/README.md#L11-L36), every positive case is **100% synthetic** (`SYNTHETIC_ACCEPTED_NOT_R3_PASS` / `WIRING_RETURNED_NOT_R3_PASS`), no Chromium binary is started, and `launch_real()` / `host_session()` unconditionally reject. **Synthetic pass != R3 runtime pass.** |
| **`D:\FlowTracer`** (`feat/vercel-zero-card@7c5c043`) | **`Ran 24 tests in 1.119s — FAILED (failures=1, errors=3)` (`RC=1`)** | Root checkout contains the earlier 24-test revision checked out on Windows with CRLF (`\r\n`) line endings. `ContractClosureTests.test_manifest_raw_git_blob_closure` fails because raw disk bytes hash to `ab3331e9a1feef3d6cbc091b55921e750c1da690a9439aa8003468cb7dbe4c1a` (CRLF) instead of `execution-inputs.json`'s LF SHA-256 `f33ab56f6623b81cbecb1cb29c978e1882a602ff49bc668e0470b55a79784b44`, cascading into 3 `H1Tests` errors (`contract.Rejected: candidate_leaf_mismatch` and `driver_or_mapping_failed`). |

---

## 4. Deep Dive: WP-3 Dynamic Browser Architecture & Technical Blockers

Inspection of [`docs/41-ACQ1-WP3-REMEDIATION-EVIDENCE-ADMISSION.md`](file:///D:/FlowTracer/docs/41-ACQ1-WP3-REMEDIATION-EVIDENCE-ADMISSION.md) through `docs/53-R3-INTERNAL-SOURCE-PROBE.md`, [`docs/68-ACQ1-CAPABILITY-MANIFEST.md`](file:///D:/FlowTracer/docs/68-ACQ1-CAPABILITY-MANIFEST.md), [`docs/79-WP3-FAILCLOSED-INTERNAL-CONTRACT.md`](file:///C:/Users/liuj/.codex/worktrees/wp3-scrapling-research/FlowTracer/docs/79-WP3-FAILCLOSED-INTERNAL-CONTRACT.md), and `backend/experiments/browser-{r1,r1c,r1d,r1e,r2c,r3}` establishes the exact boundary between accepted historical building blocks and open release blockers:

### 4.1 Historical Accepted Building Blocks (`R1E` & `R2C-A4`)

1. **Deterministic Supply-Chain & Runtime Identity v2 (`R1E`, PR #66, `docs/48`):**
   - Earlier `R2C-A2` (`docs/46` §7) halted because `useradd --create-home --uid 10001 flowtracer` wrote the UTC epoch-day (`20715` vs `20716`) into field 3 (`sp_lstchg`) of `/etc/shadow`, breaking byte-for-byte rootfs identity.
   - `R1E` normalized account creation and froze a **10,340-entry** Runtime Identity v2 manifest (`1,750,557` payload bytes; payload SHA-256 `5f4cf5acdf06a86f9b8907375f6f8f239ecf18152762b889f1e254b01e447e3b`; manifest SHA-256 `f8d8bd0b64dfac53e244b00f29fbc9f18ed44b94491323b3f49ba2af191912e8`), locking Chrome for Testing `151.0.7922.34` (`/opt/browser-r1c/chromium-1234/chrome-linux64/chrome`), 206 Debian packages, and 231 CycloneDX SBOM components.
2. **Controlled Egress Proxy & Dual Internal Subnets (`R2C-A4`, PR #68, `backend/experiments/browser-r2c/r2c_a4/compose.yaml` & `evidence/r2c-a4/browser-result.json`):**
   - Browser container runs as `user: "10001:10001"`, `read_only: true`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `privileged: false`, `/tmp` tmpfs (`256m`, `rw,nosuid,noexec`), `pids_limit: 128`, `mem_limit: 768m`, `cpus: 1.0`, `dns: 198.51.100.40`.
   - Network isolation uses two Docker `internal: true` bridge subnets:
     - `r2c_browser` (`198.51.100.0/24`): browser (`198.51.100.10`), CONNECT egress proxy (`198.51.100.20:18080`), Redis (`198.51.100.30`), authoritative DNS canary (`198.51.100.40`).
     - `r2c_fixture` (`192.0.2.0/24`): HTTPS fixture (`192.0.2.10:8443`), dual-homed egress proxy (`192.0.2.20`), decoy (`192.0.2.30:9090`).
   - Retained `r2c-a4/browser-result.json` proves direct TCP bypass attempts from `198.51.100.10` to `192.0.2.10:8443`, `192.0.2.30:9090`, host gateway `192.168.65.254:49274`, and control canary `203.0.113.10:49274` all fail with `errno: 101` (`ENETUNREACH`), while the egress proxy rejects `absolute_form` (`405`) and DNS-rebinding, metadata, private, loopback, link-local, multicast, direct-IP, and dangerous-port targets (`403`), rendering `"dynamic-rendered"` (`4519 ms`) and `"redirect-rendered"` (`2430 ms`) with `terminal_browser_processes: []`.

### 4.2 Active R3 Blockers & Scrapling `0.4.15` Source Findings

Direct source inspection of installed Scrapling `0.4.15` (`D:\FlowTracer-wt\backend\backend\.venv\Lib\site-packages\scrapling`) and FlowTracer's R3 experiments confirms four compounding blockers:

1. **Playwright `1.62.0` vs. Patchright `1.62.3` Driver Split:**
   - `DynamicFetcher.fetch` (`scrapling/fetchers/chrome.py:4,11`) delegates to `DynamicSession` / `AsyncDynamicSession` in `scrapling/engines/_browsers/_controllers.py:4-11`, which imports standard **`playwright.sync_api.sync_playwright`** and **`playwright.async_api.async_playwright`** (`playwright==1.62.0` in R1C/R2C).
   - `patchright==1.62.3` (`patchright.sync_api` / `patchright.async_api`) is imported **only** in `scrapling/engines/_browsers/_stealth.py:8-9` (`StealthySession`), which WP-3 does not admit. Any security audit assuming Patchright launch flags or driver bundle behavior on `DynamicFetcher` is invalid (`docs/50` §1.1).
2. **`_controllers.py` Swallows `page_setup` & `page_action` Exceptions Before `page.goto`:**
   - In `scrapling/engines/_browsers/_controllers.py` lines **155–162** (sync `DynamicSession`) and lines **344–351** (async `AsyncDynamicSession`), Scrapling wraps `params.page_setup(page)` inside `try ... except Exception as e: log.error(f"Error executing page_setup: {e}")` and **unconditionally proceeds to `first_response = page.goto(url, referer=referer)`**! The same `except Exception` swallow wraps `params.page_action(page)` at lines **168–172** and **357–361** (and identically in `_stealth.py:249-256, 537-544`).
   - Consequently, raising a standard Python `Exception` when policy hook installation, extension readiness, or runtime identity fails inside `page_setup` **fails open** and navigates to the target URL anyway. Fixing this requires an irreversible out-of-band denial latch (`CallbackGuard` / `CallbackAbort(BaseException)`) paired with supervisor-enforced egress sealing and process-tree termination (`composite_v1`, `docs/79`).
3. **Dedicated Worker `wss://` Bypasses CDP `Network.setBlockedURLs`:**
   - Negative diagnostic `flowtracer-r3-native-worker-ws-20260928-01` (`docs/50`) demonstrated that even after CDP `Network.setBlockedURLs` returns ACK, Dedicated Worker `wss://` handshakes bypass CDP interception and hit the egress proxy—failing the R3 dual-layer requirement (application layer must deny before network backstop).
   - To close this, `backend/experiments/browser-r3/dnr_runtime/` mounts a read-only Manifest V3 extension into `/opt/flowtracer-r3-dnr/{manifest.json,rules.json,observer.js,audit.html,audit.js}` with `declarativeNetRequest` rule `{"id": 1, "priority": 1, "action": {"type": "block"}, "condition": {"resourceTypes": ["websocket"]}}`. However, full end-to-end host attestation binding Dedicated Worker script readiness, MV3 DNR rule match receipts, Service Worker/popup pre-creation denial, and per-request HTTPS CONNECT tunnel correlation remains unclosed (`composite_v1/README.md` H2 gaps).
4. **Final Closure Sprint Verdict (`final-composite-20261003-01/REPORT.md` on `fix/wp3-final-closure-sprint@c338fbb`):**
   - Overall disposition: **`WP3_BLOCKED` (`R3=FAIL; R4=BLOCKED; R5=BLOCKED`)**.
   - **Frozen PID Limit Incompatibility (`P1-07: RESOURCE_CONTRACT_CHANGE_REQUIRED`):** Under the frozen `pids_limit: 128` contract, multi-process Chrome for Testing 151 fails under composite R3/R4 load. Empirical binary search recorded **highest observed FAIL = `136` PIDs** and **lowest repeatable benign PASS = `144` PIDs** (`PID 160` runs were diagnostic only, not contract-admitted).
   - **Unresolved Architecture & Policy Postures:** `P1-01` and `P1-02` remain `ARCHITECTURE_BLOCKED_TWO_POSTURES`, `P1-03` is `PARTIAL_BLOCKED`, and `architecture_gate` failed on the closure candidate diff (`introduced: 13` → `11 P1, 2 P2`), despite verified cleanup (`P1-04`), 1 GiB kernel OOM kill (`P1-05`), and 14 ordinary task probes overlapping Chromium saturation (`P1-06`).

---

## 5. Implications for Paddock Sprint 001 Integration

1. **Clean Seam via `FlowTracerClient`:** Paddock's native iOS 26 app consumes published, disambiguated event editions over a read-only REST contract (`FlowTracerClient`), completely decoupled from FlowTracer's internal Celery workers and Scrapling adapters.
2. **Static-First F1 Event Radar:** Official F1 calendar and sporting governance sources (e.g., FIA championship calendar HTML tables, Ergast/Jolpica JSON/static endpoints via authorized producer, formula1.com static metadata) do not require WP-3 dynamic rendering for Sprint 001. Note that because `SourceType.API` currently raises `acquisition_no_backend` in [`acquisition_router.py:117-120`](file:///D:/FlowTracer/backend/app/services/acquisition_router.py#L117-L120), structured JSON feeds must either be collected as `SourceType.URL` (with JSON/HTML domain extraction) or submitted by an authorized external producer into Paddock's observation ingestion endpoint.
3. **Companion Deliverable:** See [`antigravity-wp3-reactivation-and-risks.md`](file:///D:/Paddock/docs/backend/antigravity-wp3-reactivation-and-risks.md) for the 4-option Browser Worker deployment evaluation, sequential reactivation gates (`R3 → R4 → R5 → Admission`), and prioritized Technical Risk Report.
