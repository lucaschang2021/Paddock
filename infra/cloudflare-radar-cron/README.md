# Paddock `$0` Cloudflare Worker Cron Orchestrator

Replaces unreliable GitHub Actions `schedule` crons with a deterministic Cloudflare Workers Free Tier (`100,000 req/day`, `5` Cron Triggers = **`$0/month`**) orchestrator, external dead-man's-switch probe, and persistent Cloudflare KV continuity ledger (`100k` reads/day, `1k` writes/day Free Tier; `96` cycles/day × `3` writes = `288` writes/day).

## What It Does (`*/15 * * * *`)
1. **External Health & Delta Probe**: Fetches `https://paddock-api.vercel.app/health/ready`, `/v1/scheduler/health`, `/v1/events?limit=20`, and `/v1/events/changes?since_seq=0&limit=1`, measuring `probe_latency_ms` and capturing `head_seq` + `per_source_summary`.
2. **Reliable Workflow Dispatch**:
   - Every 30 min (`minute < 15` or `30 <= minute < 45`): dispatches `paddock-intelligence-loop.yml` (`dry_run=false`).
   - Every 60 min (`minute < 15`): dispatches `paddock-watchdog.yml` to capture 90-day acceptance snapshots.
3. **72h / 168h KV Continuity Persistence (`env.PADDOCK_WATCHDOG_KV`)**:
   - Stores each cycle under `snap:<ISO-UTC>` (`expirationTtl: 1209600` = 14 days), updates `latest`, and maintains rolling `index` capped at `672` entries (`7 days` at 15-min cadence). Gracefully degrades to in-memory if unbound.
4. **Alerting**: Posts JSON alert to `ALERT_WEBHOOK_URL` if `/health/ready` fails, `events == 0`, `degraded_sources > 0`, or GitHub dispatch returns non-204.
5. **Read-Only Telemetry Endpoints** (zero secrets exposed):
   - `GET /status` — live probe + latest persisted run snapshot.
   - `GET /history?hours=72` (or `hours=168`, optional `limit=96..672`) — computes real aggregate acceptance metrics (`snapshots_count`, `expected_snapshots`, `uptime_pct`, `non_empty_events_pct`, `degraded_snapshots`, `avg_probe_latency_ms`, `min_events`, `max_events`, `latest_head_seq`, and recent `snapshots`).

## Deploy (`$0` Free Tier)

```bash
cd infra/cloudflare-radar-cron
npx wrangler login
# Optional (recommended for persistent 72h/168h KV history):
npx wrangler kv namespace create PADDOCK_WATCHDOG_KV
# Paste the returned id into wrangler.jsonc under "kv_namespaces"

npx wrangler secret put GH_DISPATCH_TOKEN    # Fine-grained PAT: Actions (read/write) on lucaschang2021/Paddock
# Optional:
npx wrangler secret put ALERT_WEBHOOK_URL    # Discord / Slack / webhook URL
npx wrangler secret put MANUAL_TRIGGER_SECRET
npx wrangler deploy
```
