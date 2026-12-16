/**
 * Paddock $0 Cloudflare Worker Cron Orchestrator & External Dead-Man's-Switch.
 *
 * Runs every 15 minutes on Cloudflare Workers Free Tier (100k req/day, 5 Cron Triggers = $0/mo):
 * 1. Probes Paddock production (`/health/ready`, `/v1/scheduler/health`, `/v1/events?limit=20`).
 * 2. Dispatches GitHub Actions `paddock-intelligence-loop.yml` every 30 min (minute 0..14 & 30..44)
 *    and `paddock-watchdog.yml` hourly (minute 0..14) via `GH_DISPATCH_TOKEN` to defeat GH cron silence.
 * 3. Sends structured alert JSON to `ALERT_WEBHOOK_URL` on outages, empty feed, or degraded sources.
 * 4. Exposes `GET /status` (read-only, zero secrets) and `POST /trigger` (secret-gated).
 */

let lastRunReport = null;

async function fetchJsonWithTimeout(url, options = {}, timeoutMs = 12000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort("timeout"), timeoutMs);
  try {
    const resp = await fetch(url, { ...options, signal: controller.signal });
    const text = await resp.text();
    let json = null;
    try {
      json = text ? JSON.parse(text) : null;
    } catch {
      json = null;
    }
    return { ok: resp.ok, status: resp.status, json, rawSnippet: text.slice(0, 200) };
  } catch (err) {
    return { ok: false, status: 0, json: null, error: String(err) };
  } finally {
    clearTimeout(timer);
  }
}

async function dispatchGitHubWorkflow(env, workflowFile, inputs = {}) {
  const token = (env.GH_DISPATCH_TOKEN || "").trim();
  if (!token) {
    return { skipped: true, reason: "GH_DISPATCH_TOKEN_unset" };
  }
  const owner = env.GITHUB_OWNER || "lucaschang2021";
  const repo = env.GITHUB_REPO || "Paddock";
  const ref = env.GITHUB_REF || "main";
  const url = `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflowFile}/dispatches`;
  const res = await fetchJsonWithTimeout(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "Content-Type": "application/json",
      "User-Agent": "PaddockCFWatchdog/1.0",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: JSON.stringify({ ref, inputs }),
  });
  return {
    workflow: workflowFile,
    dispatched: res.status === 204,
    http_status: res.status,
    error: res.status === 204 ? null : res.error || res.rawSnippet || `http_${res.status}`,
  };
}

async function probePaddock(env) {
  const base = (env.PADDOCK_API_BASE_URL || "https://paddock-api.vercel.app").replace(/\/+$/, "");
  const headers = { Accept: "application/json", "User-Agent": "PaddockCFWatchdog/1.0" };

  const [ready, health, events] = await Promise.all([
    fetchJsonWithTimeout(`${base}/health/ready`, { headers }),
    fetchJsonWithTimeout(`${base}/v1/scheduler/health`, { headers }),
    fetchJsonWithTimeout(`${base}/v1/events?limit=20`, { headers }),
  ]);

  const readyOk = ready.status === 200 && ready.json?.status === "ready";
  const eventCount = Array.isArray(events.json?.items) ? events.json.items.length : 0;
  const schedStatus = health.json?.status || "unknown";
  const degradedSources = Number(health.json?.degraded_sources ?? 0);
  const staleSources = Number(health.json?.stale_sources ?? 0);
  const healthySources = Number(health.json?.healthy_sources ?? 0);
  const runs24h = Number(health.json?.total_runs_24h ?? 0);

  return {
    base_url: base,
    ready_http: ready.status,
    ready_ok: readyOk,
    migration_head: ready.json?.migration_head || null,
    scheduler_http: health.status,
    scheduler_status: schedStatus,
    healthy_sources: healthySources,
    stale_sources: staleSources,
    degraded_sources: degradedSources,
    total_runs_24h: runs24h,
    events_http: events.status,
    event_count_sample: eventCount,
    alerts: Array.isArray(health.json?.alerts) ? health.json.alerts.slice(0, 10) : [],
  };
}

async function sendAlertIfNeeded(env, report) {
  const webhook = (env.ALERT_WEBHOOK_URL || "").trim();
  const problems = [];
  if (!report.probe.ready_ok) problems.push(`ready_http=${report.probe.ready_http}`);
  if (report.probe.event_count_sample === 0) problems.push("events_empty");
  if (report.probe.degraded_sources > 0) {
    problems.push(`degraded_sources=${report.probe.degraded_sources}`);
  }
  for (const d of report.dispatches) {
    if (!d.skipped && !d.dispatched) {
      problems.push(`dispatch_failed:${d.workflow}:${d.http_status}`);
    }
  }
  report.problems = problems;
  if (problems.length === 0 || !webhook) {
    return { sent: false, problem_count: problems.length };
  }
  const payload = {
    text: `[Paddock Watchdog Alert] ${problems.join(", ")} @ ${report.checked_at}`,
    content: `[Paddock Watchdog Alert] ${problems.join(", ")} @ ${report.checked_at}`,
    report,
  };
  const res = await fetchJsonWithTimeout(webhook, {
    method: "POST",
    headers: { "Content-Type": "application/json", "User-Agent": "PaddockCFWatchdog/1.0" },
    body: JSON.stringify(payload),
  });
  return { sent: res.ok, http_status: res.status, problem_count: problems.length };
}

async function runCycle(env, scheduledTimeMs, forceAll = false) {
  const now = new Date(scheduledTimeMs || Date.now());
  const minute = now.getUTCMinutes();
  const probe = await probePaddock(env);

  const dispatches = [];
  const shouldRunIntel = forceAll || minute < 15 || (minute >= 30 && minute < 45);
  const shouldRunWatchdog = forceAll || minute < 15;

  if (shouldRunIntel) {
    dispatches.push(
      await dispatchGitHubWorkflow(env, env.INTEL_WORKFLOW || "paddock-intelligence-loop.yml", {
        dry_run: "false",
      })
    );
  }
  if (shouldRunWatchdog) {
    dispatches.push(
      await dispatchGitHubWorkflow(env, env.WATCHDOG_WORKFLOW || "paddock-watchdog.yml", {})
    );
  }

  const report = {
    checked_at: now.toISOString(),
    utc_minute: minute,
    probe,
    dispatches,
    problems: [],
  };
  report.alert = await sendAlertIfNeeded(env, report);
  lastRunReport = report;
  return report;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runCycle(env, event.scheduledTime, false));
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/status")) {
      const liveProbe = await probePaddock(env);
      return Response.json(
        {
          service: "paddock-radar-cron",
          cron: "*/15 * * * *",
          gh_dispatch_configured: Boolean((env.GH_DISPATCH_TOKEN || "").trim()),
          alert_webhook_configured: Boolean((env.ALERT_WEBHOOK_URL || "").trim()),
          live_probe: liveProbe,
          last_scheduled_run: lastRunReport,
        },
        { status: liveProbe.ready_ok ? 200 : 503 }
      );
    }

    if (request.method === "POST" && url.pathname === "/trigger") {
      const secret = (env.MANUAL_TRIGGER_SECRET || "").trim();
      if (!secret) {
        return Response.json({ error: "trigger_disabled" }, { status: 503 });
      }
      const auth = request.headers.get("Authorization") || "";
      if (auth !== `Bearer ${secret}`) {
        return Response.json({ error: "unauthorized" }, { status: 401 });
      }
      const report = await runCycle(env, Date.now(), true);
      return Response.json(report, { status: 200 });
    }

    return Response.json({ error: "not_found" }, { status: 404 });
  },
};
