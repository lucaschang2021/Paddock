# Paddock `$0` Cloudflare Worker Cron Orchestrator

Replaces unreliable GitHub Actions `schedule` crons with a deterministic Cloudflare Workers Free Tier (`100,000 req/day`, `5` Cron Triggers = **`$0/month`**) orchestrator + independent dead-man's-switch probe.

## What It Does (`*/15 * * * *`)
1. **External Health Probe**: Fetches `https://paddock-api.vercel.app/health/ready`, `/v1/scheduler/health`, and `/v1/events?limit=20`.
2. **Reliable Workflow Dispatch**:
   - Every 30 min (`minute < 15` or `30 <= minute < 45`): dispatches `paddock-intelligence-loop.yml` (`dry_run=false`).
   - Every 60 min (`minute < 15`): dispatches `paddock-watchdog.yml` to capture 90-day acceptance snapshots.
3. **Alerting**: Posts JSON alert to `ALERT_WEBHOOK_URL` if `/health/ready` fails, `events == 0`, `degraded_sources > 0`, or GitHub dispatch returns non-204.
4. **Status Endpoint**: `GET /status` returns current live probe + `last_scheduled_run` summary (zero secrets exposed).

## Deploy (`$0` Free Tier)

```bash
cd infra/cloudflare-radar-cron
npx wrangler login
npx wrangler secret put GH_DISPATCH_TOKEN    # Fine-grained PAT: Actions (read/write) on lucaschang2021/Paddock
# Optional:
npx wrangler secret put ALERT_WEBHOOK_URL    # Discord / Slack / webhook URL
npx wrangler secret put MANUAL_TRIGGER_SECRET
npx wrangler deploy
```
