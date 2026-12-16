# Paddock Authoritative Branch Reconciliation & Production Baseline

> Audited: `2026-12-16` (git ancestry, GitHub Actions workflow state, and live Vercel deployment verification).

## 1. Authoritative Branch Map (Single Source of Truth)

| Domain | Authoritative Branch | Head SHA | Live Target / Verification |
|---|---|---|---|
| **Backend + Intelligence Pipeline** | `neon/paddock-live-v2` | `9b70618` (`9b706182aa499652ea7f6aeaddb1e9f2e7a8e29f`) | **LIVE in production** on `https://paddock-api.vercel.app` (`dpl_2jriXZNHTyssFRVvN9usikptwnvt`, rollback `dpl_GgyM117wtQMDvHxhuiG8iTcCzD29`); PG16 `Backend CI` Run `49747596287` GREEN. |
| **Native iOS 26 Client** | `neon/ios-live-v2` | `1402f8d` (`1402f8de152ac2b6ce74d72335b61e6106112c95`) | Verified on real `macos-26` / Xcode 26.5 / iOS 26 Simulator against live `https://paddock-api.vercel.app` (Run `49746980566`: `34/34` `PaddockReaderTests` incl. `PublishedReaderTests`, `2/2` UI tests GREEN). |
| **Default Branch (`main`)** | `main` | `e997e52` (`e997e52f5d4c3db644a7c910454683e2b989c6b3`) | Keeps original iOS `main` tree untouched + hosts `.github/workflows/paddock-intelligence-loop.yml` and `.github/workflows/paddock-watchdog.yml` with `ref: neon/paddock-live-v2`. Protected against accidental Vercel overwrite via `commandForIgnoringBuildStep`. |

## 2. Commit Ancestry Proof (Why `neon/paddock-live-v2` Supersedes All Legacy Backend Branches)

Verified directly via `git rev-list --left-right --count` from `D:\Paddock\.worktrees\neon-live-backend`:

| Comparison (`LEFT...RIGHT`) | Left-Only (Ahead) | Right-Only (Behind) | Reconciliation Verdict |
|---|---:|---:|---|
| `neon/paddock-live-v2` (`9b70618`) vs `origin/feat/sprint-003.1-muse-integration` (`bcac958`) | **14** | **0** | **Strict fast-forward superset.** `bcac958` is 100% contained in `neon/paddock-live-v2` (`0` commits behind). |
| `neon/paddock-live-v2` (`9b70618`) vs `codex/intelligence-network` (`8761e4e`, local-only) | **8** | **0** | **Strict fast-forward superset.** `8761e4e` is 100% contained in `neon/paddock-live-v2` (`0` commits behind). |
| `neon/paddock-live-v2` (`9b70618`) vs `origin/codex/muse-staging` (`4ec1bc6`) | 18 | 37 | Diverged iOS-heavy staging branch; its iOS track is reconciled via `neon/ios-live-v2` (`8` ahead / `8` behind `codex/muse-staging`). Do NOT deploy backend from `codex/muse-staging`. |
| `neon/paddock-live-v2` (`9b70618`) vs `origin/main` (`e997e52`) | 22 | 1 | The single `main`-only commit is `e997e52` (workflow registration pointing to `ref: neon/paddock-live-v2`). |
| `neon/ios-live-v2` (`1402f8d`) vs `origin/main` (`e997e52`) | 41 | 1 | `neon/ios-live-v2` is the authoritative iOS v2 client branch (`1` behind `main` only for workflow commit `e997e52`). |

**Operational Rule:**
- **Backend changes & Vercel production promotions** MUST cut from `neon/paddock-live-v2` only.
- **iOS changes** MUST cut from `neon/ios-live-v2` only.
- **Legacy branches** (`feat/sprint-003.1-muse-integration`, `feat/sprint-003a-production-receiver`, `codex/intelligence-network`, `codex/muse-staging`) are historical baselines — do not push new production work to them.

## 3. Root-Cause Diagnosis: GitHub Actions `schedule` Cron Silence (0 Runs in 7 Hours)

Observed between `2026-12-16T07:31:24Z` (commit `e997e52` on `main`) and `2026-12-16T14:52Z` (~7.3 hours):

### Verified Facts (Not a Configuration Bug)
1. **Workflow state**: Both workflows are registered on `default_branch="main"` and `state="active"`:
   - `456179774` — `.github/workflows/paddock-intelligence-loop.yml` (`cron: "*/30 * * * *"`, `created_at: 2026-12-16T15:31:24+08:00`)
   - `456179777` — `.github/workflows/paddock-watchdog.yml` (`cron: "0 * * * *"`, `created_at: 2026-12-16T15:31:24+08:00`)
2. **YAML & runtime validity**: Both workflows executed cleanly via `workflow_dispatch` (Runs `49744528696`, `49744941131`, `49746312332`, `49746641281`, `49746994152`).
3. **Repo & Actions permissions**: `lucaschang2021/Paddock` is public (`private: false`, `archived: false`, `disabled: false`, `fork: false`), `default_branch: "main"`, `actions/permissions: {enabled: true, allowed_actions: "all"}`.
4. **Actual `schedule` triggers fired**: **0** (all 5 recorded runs across both workflows have `event: "workflow_dispatch"`).

### Root Causes
1. **Thundering-herd `:00` / `:30` cron slots on GitHub Free/Public Actions**: GitHub Actions `on.schedule` is explicitly best-effort with zero SLA. Workflows scheduled on exact `:00` (`0 * * * *`) and `:30` (`*/30 * * * *`) UTC boundaries experience heavy global queue contention and are frequently delayed or silently dropped rather than backfilled.
2. **Newly registered schedule cold-start throttling**: Freshly committed `on.schedule` workflows on a repository with no prior scheduled history can experience multi-hour scheduler indexing/throttling lag on GitHub's cron dispatcher.

### Required Remediation
1. **Primary deterministic orchestrator**: Drive both `paddock-intelligence-loop.yml` and `paddock-watchdog.yml` via an external `$0` Cloudflare Worker Cron (`infra/cloudflare-radar-cron/`, firing GitHub `workflow_dispatch` on a deterministic cadence + running an independent `/health/ready` & `/v1/scheduler/health` dead-man's-switch).
2. **Secondary fallback hardening**: If GitHub `on.schedule` is kept as a backup on `main`, offset minutes away from `:00`/`:30` (e.g., `13,43 * * * *` and `23 * * * *`).
