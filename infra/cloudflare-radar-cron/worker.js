/**
 * Paddock $0 Cloudflare Worker Cron Orchestrator, External Dead-Man's-Switch & 72h/168h KV Evidence Recorder.
 *
 * Runs every 15 minutes on Cloudflare Workers Free Tier (100k req/day, 5 Cron Triggers = $0/mo)
 * and persists compact snapshots to Cloudflare KV Free Tier (100k reads/day, 1k writes/day;
 * 96 cycles/day * 3 KV writes = 288 writes/day):
 * 1. Probes Paddock production (`/health/ready`, `/v1/scheduler/health`, `/v1/events?limit=20`, `/v1/events/changes?since_seq=0&limit=1`).
 * 2. Dispatches GitHub Actions `paddock-intelligence-loop.yml` every 30 min (minute 0..14 & 30..44)
 *    and `paddock-watchdog.yml` hourly (minute 0..14) via `GH_DISPATCH_TOKEN` to defeat GH cron silence.
 * 3. Persists `snap:<ISO-UTC>` (14-day TTL), `latest`, and rolling `index` (672 entries = 168h / 7d) to `env.PADDOCK_WATCHDOG_KV` (with graceful in-memory fallback).
 * 4. Sends structured alert JSON to `ALERT_WEBHOOK_URL` on outages, empty feed, or degraded sources.
 * 5. Exposes `GET /status`, `GET /history?hours=72|168` (read-only, zero secrets), and `POST /trigger` (secret-gated).
 */

const SNAPSHOT_TTL_SECONDS = 1209600; // 14 days
const MAX_INDEX_ENTRIES = 672; // 7 days * 24h * 4 cycles/hour

let lastRunReport = null;
let memoryIndex = [];

function round2(value) {
  return Math.round(value * 100) / 100;
}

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
    return { skipped: true, workflow: workflowFile, reason: "GH_DISPATCH_TOKEN_unset" };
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

function summarizeSources(rawSources) {
  if (!Array.isArray(rawSources)) return [];
  return rawSources
    .filter((s) => s && (s.enabled || Number(s.runs_24h ?? 0) > 0 || s.health_status === "degraded"))
    .slice(0, 20)
    .map((s) => ({
      source_id: s.source_id,
      enabled: Boolean(s.enabled),
      health_status: s.health_status || "unknown",
      last_status: s.last_status || null,
      last_error_code: s.last_error_code || null,
      runs_24h: Number(s.runs_24h ?? 0),
      last_run_at: s.last_run_at || null,
    }));
}

async function probePaddock(env) {
  const base = (env.PADDOCK_API_BASE_URL || "https://paddock-api.vercel.app").replace(/\/+$/, "");
  const headers = { Accept: "application/json", "User-Agent": "PaddockCFWatchdog/1.0" };
  const startedAt = Date.now();

  const [ready, health, events, changes] = await Promise.all([
    fetchJsonWithTimeout(`${base}/health/ready`, { headers }),
    fetchJsonWithTimeout(`${base}/v1/scheduler/health`, { headers }),
    fetchJsonWithTimeout(`${base}/v1/events?limit=20`, { headers }),
    fetchJsonWithTimeout(`${base}/v1/events/changes?since_seq=0&limit=1`, { headers }),
  ]);

  const probeLatencyMs = Math.max(0, Date.now() - startedAt);
  const readyOk = ready.status === 200 && ready.json?.status === "ready";
  const eventCount = Array.isArray(events.json?.items) ? events.json.items.length : 0;
  const rawHeadSeq = changes.json?.head_seq;
  const headSeq = Number.isFinite(Number(rawHeadSeq)) ? Number(rawHeadSeq) : null;
  const schedStatus = health.json?.status || "unknown";
  const degradedSources = Number(health.json?.degraded_sources ?? 0);
  const staleSources = Number(health.json?.stale_sources ?? 0);
  const healthySources = Number(health.json?.healthy_sources ?? 0);
  const runs24h = Number(health.json?.total_runs_24h ?? 0);

  return {
    base_url: base,
    probe_latency_ms: probeLatencyMs,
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
    changes_http: changes.status,
    head_seq: headSeq,
    per_source_summary: summarizeSources(health.json?.sources),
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

function buildSnapshotRecords(report) {
  const snapKey = `snap:${report.checked_at}`;
  const snapshot = {
    key: snapKey,
    checked_at: report.checked_at,
    utc_minute: report.utc_minute,
    probe_latency_ms: report.probe.probe_latency_ms,
    ready_http: report.probe.ready_http,
    ready_ok: report.probe.ready_ok,
    migration_head: report.probe.migration_head,
    scheduler_status: report.probe.scheduler_status,
    event_count_sample: report.probe.event_count_sample,
    head_seq: report.probe.head_seq,
    healthy_sources: report.probe.healthy_sources,
    stale_sources: report.probe.stale_sources,
    degraded_sources: report.probe.degraded_sources,
    total_runs_24h: report.probe.total_runs_24h,
    per_source_summary: report.probe.per_source_summary,
    dispatches: report.dispatches,
    problems: report.problems,
    alert: report.alert,
  };
  const indexEntry = {
    key: snapKey,
    checked_at: report.checked_at,
    probe_latency_ms: report.probe.probe_latency_ms,
    ready_ok: report.probe.ready_ok,
    event_count_sample: report.probe.event_count_sample,
    head_seq: report.probe.head_seq,
    healthy_sources: report.probe.healthy_sources,
    stale_sources: report.probe.stale_sources,
    degraded_sources: report.probe.degraded_sources,
    total_runs_24h: report.probe.total_runs_24h,
    dispatches_count: report.dispatches.filter((d) => d.dispatched).length,
    problems: report.problems,
  };
  return { snapKey, snapshot, indexEntry };
}

async function persistSnapshot(env, report) {
  const { snapKey, snapshot, indexEntry } = buildSnapshotRecords(report);
  memoryIndex = [...memoryIndex.filter((e) => e.key !== snapKey), indexEntry].slice(-MAX_INDEX_ENTRIES);

  const kv = env.PADDOCK_WATCHDOG_KV;
  if (!kv) {
    return { persisted: true, storage: "memory", key: snapKey, index_size: memoryIndex.length };
  }

  try {
    const existing = await kv.get("index", "json");
    const existingEntries = Array.isArray(existing?.entries) ? existing.entries : [];
    const nextEntries = [
      ...existingEntries.filter((e) => e && e.key !== snapKey),
      indexEntry,
    ].slice(-MAX_INDEX_ENTRIES);
    const nextIndex = {
      updated_at: report.checked_at,
      keys: nextEntries.map((e) => e.key),
      entries: nextEntries,
    };

    const ttlOpt = { expirationTtl: SNAPSHOT_TTL_SECONDS };
    await Promise.all([
      kv.put(snapKey, JSON.stringify(snapshot), ttlOpt),
      kv.put("latest", JSON.stringify(snapshot), ttlOpt),
      kv.put("index", JSON.stringify(nextIndex), ttlOpt),
    ]);
    return { persisted: true, storage: "kv", key: snapKey, index_size: nextEntries.length };
  } catch (err) {
    return {
      persisted: false,
      storage: "memory_fallback",
      key: snapKey,
      error: String(err),
      index_size: memoryIndex.length,
    };
  }
}

async function loadHistoryMetrics(env, hoursParam, limitParam) {
  const parsedHours = Number(hoursParam ?? 72);
  const hours = Number.isFinite(parsedHours) ? Math.min(336, Math.max(1, parsedHours)) : 72;
  const parsedLimit = Number(limitParam ?? 96);
  const limit = Number.isFinite(parsedLimit)
    ? Math.min(MAX_INDEX_ENTRIES, Math.max(0, Math.floor(parsedLimit)))
    : 96;

  const kv = env.PADDOCK_WATCHDOG_KV;
  let storage = "memory";
  let entries = memoryIndex;

  if (kv) {
    storage = "kv";
    try {
      const idx = await kv.get("index", "json");
      entries = Array.isArray(idx?.entries) ? idx.entries : [];
    } catch {
      storage = "memory_fallback";
    }
  }

  const nowMs = Date.now();
  const windowStartMs = nowMs - hours * 3600 * 1000;
  const windowEntries = entries.filter((e) => {
    const ts = Date.parse(e?.checked_at || "");
    return Number.isFinite(ts) && ts >= windowStartMs;
  });

  const count = windowEntries.length;
  const expectedSnapshots = Math.round(hours * 4);
  let readyOkCount = 0;
  let nonEmptyCount = 0;
  let degradedSnapshots = 0;
  let latencySum = 0;
  let minEvents = Infinity;
  let maxEvents = -Infinity;
  let latestHeadSeq = null;

  for (const e of windowEntries) {
    if (e.ready_ok) readyOkCount += 1;
    const evCount = Number(e.event_count_sample ?? 0);
    if (evCount > 0) nonEmptyCount += 1;
    if (evCount < minEvents) minEvents = evCount;
    if (evCount > maxEvents) maxEvents = evCount;
    if (!e.ready_ok || Number(e.degraded_sources ?? 0) > 0 || (Array.isArray(e.problems) && e.problems.length > 0)) {
      degradedSnapshots += 1;
    }
    latencySum += Number(e.probe_latency_ms ?? 0);
    if (e.head_seq !== null && e.head_seq !== undefined) {
      latestHeadSeq = Number(e.head_seq);
    }
  }

  if (latestHeadSeq === null && entries.length > 0) {
    for (let i = entries.length - 1; i >= 0; i -= 1) {
      if (entries[i]?.head_seq !== null && entries[i]?.head_seq !== undefined) {
        latestHeadSeq = Number(entries[i].head_seq);
        break;
      }
    }
  }

  return {
    service: "paddock-radar-cron",
    kv_configured: Boolean(kv),
    storage,
    hours,
    window_start: new Date(windowStartMs).toISOString(),
    window_end: new Date(nowMs).toISOString(),
    snapshots_count: count,
    expected_snapshots: expectedSnapshots,
    coverage_pct: expectedSnapshots > 0 ? round2((count / expectedSnapshots) * 100) : 0,
    uptime_pct: count > 0 ? round2((readyOkCount / count) * 100) : null,
    non_empty_events_pct: count > 0 ? round2((nonEmptyCount / count) * 100) : null,
    degraded_snapshots: degradedSnapshots,
    avg_probe_latency_ms: count > 0 ? Math.round(latencySum / count) : null,
    min_events: count > 0 ? minEvents : null,
    max_events: count > 0 ? maxEvents : null,
    latest_head_seq: latestHeadSeq,
    snapshots: limit > 0 ? windowEntries.slice(-limit).reverse() : [],
  };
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
  report.persistence = await persistSnapshot(env, report);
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
      let latestSnapshot = lastRunReport;
      if (!latestSnapshot && env.PADDOCK_WATCHDOG_KV) {
        try {
          latestSnapshot = await env.PADDOCK_WATCHDOG_KV.get("latest", "json");
        } catch {
          latestSnapshot = null;
        }
      }
      return Response.json(
        {
          service: "paddock-radar-cron",
          cron: "*/15 * * * *",
          kv_configured: Boolean(env.PADDOCK_WATCHDOG_KV),
          gh_dispatch_configured: Boolean((env.GH_DISPATCH_TOKEN || "").trim()),
          alert_webhook_configured: Boolean((env.ALERT_WEBHOOK_URL || "").trim()),
          live_probe: liveProbe,
          last_scheduled_run: latestSnapshot,
        },
        { status: liveProbe.ready_ok ? 200 : 503 }
      );
    }

    if (request.method === "GET" && url.pathname === "/history") {
      const history = await loadHistoryMetrics(
        env,
        url.searchParams.get("hours"),
        url.searchParams.get("limit")
      );
      return Response.json(history, { status: 200 });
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
