"""SQLite-backed Adaptive Polling & HTTP 429 Backoff Scheduler for Paddock Radar.

Manages per-source dynamic polling intervals and host-level HTTP 429 circuit breaking:
  - FAST tier (5-15 min): high-yield sources, imminent booking windows (< 48h),
    recently changed events, or active race-weekend host boosts.
  - NORMAL tier (30-60 min): standard active official/news hubs.
  - SLOW tier (6-24 h): persistently quiet / zero-yield sources.
  - HTTP 429 Immediate Stop + Exponential Backoff: honors Retry-After header and
    trips a host-level cooldown so no sibling source hammers a rate-limited host.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

FAST_MIN_SECONDS = 5 * 60
FAST_DEFAULT_SECONDS = 10 * 60
FAST_MAX_SECONDS = 15 * 60
NORMAL_DEFAULT_SECONDS = 30 * 60
NORMAL_MAX_SECONDS = 60 * 60
SLOW_MIN_SECONDS = 6 * 3600
SLOW_MAX_SECONDS = 24 * 3600
BASE_429_BACKOFF_SECONDS = 15 * 60
BASE_ERROR_BACKOFF_SECONDS = 10 * 60
MAX_BACKOFF_SECONDS = 24 * 3600


@dataclass(frozen=True, slots=True)
class SourceScheduleState:
    source_id: str
    host: str
    tier: str  # "fast" | "normal" | "slow"
    interval_seconds: int
    events_found_total: int
    consecutive_empty: int
    consecutive_failures: int
    consecutive_429: int
    last_polled_at: str | None
    last_status: str | None
    last_error_code: str | None
    next_due_at: str | None
    backoff_until: str | None


@dataclass(frozen=True, slots=True)
class SourceScheduleDecision:
    source_id: str
    tier: str
    interval_seconds: int
    next_due_at: datetime
    backoff_until: datetime | None
    reason: str


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _fmt_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


class AdaptiveScheduler:
    """Persistent SQLite adaptive polling scheduler with host-level 429 circuit breaker."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> AdaptiveScheduler:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS source_state (
                source_id TEXT PRIMARY KEY,
                host TEXT NOT NULL,
                tier TEXT NOT NULL DEFAULT 'normal',
                interval_seconds INTEGER NOT NULL DEFAULT 1800,
                events_found_total INTEGER NOT NULL DEFAULT 0,
                consecutive_empty INTEGER NOT NULL DEFAULT 0,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                consecutive_429 INTEGER NOT NULL DEFAULT 0,
                last_polled_at TEXT,
                last_status TEXT,
                last_error_code TEXT,
                next_due_at TEXT,
                backoff_until TEXT
            );
            CREATE TABLE IF NOT EXISTS host_backoff (
                host TEXT PRIMARY KEY,
                consecutive_429 INTEGER NOT NULL DEFAULT 0,
                backoff_until TEXT NOT NULL,
                last_error_code TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def get_source_state(self, source_id: str) -> SourceScheduleState | None:
        row = self._conn.execute(
            "SELECT * FROM source_state WHERE source_id = ?", (source_id,)
        ).fetchone()
        if row is None:
            return None
        return SourceScheduleState(
            source_id=row["source_id"],
            host=row["host"],
            tier=row["tier"],
            interval_seconds=int(row["interval_seconds"]),
            events_found_total=int(row["events_found_total"]),
            consecutive_empty=int(row["consecutive_empty"]),
            consecutive_failures=int(row["consecutive_failures"]),
            consecutive_429=int(row["consecutive_429"]),
            last_polled_at=row["last_polled_at"],
            last_status=row["last_status"],
            last_error_code=row["last_error_code"],
            next_due_at=row["next_due_at"],
            backoff_until=row["backoff_until"],
        )

    def is_host_rate_limited(self, host: str, *, now: datetime | None = None) -> bool:
        now_dt = (now or datetime.now(UTC)).astimezone(UTC)
        clean_host = host.strip().lower()
        row = self._conn.execute(
            "SELECT backoff_until FROM host_backoff WHERE host = ?", (clean_host,)
        ).fetchone()
        if row is None:
            return False
        until = _parse_iso(row["backoff_until"])
        return until is not None and until > now_dt

    def is_source_due(
        self,
        source_id: str,
        *,
        host: str | None = None,
        now: datetime | None = None,
    ) -> tuple[bool, str]:
        """Return (True, reason) if source should be polled now, else (False, skip_reason)."""
        now_dt = (now or datetime.now(UTC)).astimezone(UTC)
        state = self.get_source_state(source_id)
        effective_host = (host or (state.host if state else "")).strip().lower()
        if effective_host and self.is_host_rate_limited(effective_host, now=now_dt):
            return False, "host_rate_limited_429"
        if state is None:
            return True, "first_poll"
        backoff = _parse_iso(state.backoff_until)
        if backoff is not None and backoff > now_dt:
            return False, "source_backoff_active"
        next_due = _parse_iso(state.next_due_at)
        if next_due is not None and next_due > now_dt:
            return False, "not_due_yet"
        return True, f"due_{state.tier}"

    def record_rate_limit_429(
        self,
        source_id: str,
        *,
        host: str,
        retry_after_seconds: float | None = None,
        now: datetime | None = None,
    ) -> SourceScheduleDecision:
        """Immediately stop polling host and apply exponential backoff (honoring Retry-After)."""
        now_dt = (now or datetime.now(UTC)).astimezone(UTC)
        clean_host = host.strip().lower()
        prev = self.get_source_state(source_id)
        host_row = self._conn.execute(
            "SELECT consecutive_429 FROM host_backoff WHERE host = ?", (clean_host,)
        ).fetchone()
        prev_host_429 = int(host_row["consecutive_429"]) if host_row else 0
        new_host_429 = prev_host_429 + 1
        new_src_429 = (prev.consecutive_429 if prev else 0) + 1
        new_failures = (prev.consecutive_failures if prev else 0) + 1

        exp_delay = min(MAX_BACKOFF_SECONDS, BASE_429_BACKOFF_SECONDS * (2 ** (new_host_429 - 1)))
        if retry_after_seconds is not None and retry_after_seconds > 0:
            delay_seconds = int(min(MAX_BACKOFF_SECONDS, max(60.0, retry_after_seconds, float(exp_delay))))
        else:
            delay_seconds = int(exp_delay)

        backoff_until = now_dt + timedelta(seconds=delay_seconds)
        self._conn.execute(
            """
            INSERT INTO host_backoff (host, consecutive_429, backoff_until, last_error_code, updated_at)
            VALUES (?, ?, ?, 'rate_limited_429', ?)
            ON CONFLICT(host) DO UPDATE SET
                consecutive_429 = excluded.consecutive_429,
                backoff_until = excluded.backoff_until,
                last_error_code = excluded.last_error_code,
                updated_at = excluded.updated_at
            """,
            (clean_host, new_host_429, _fmt_iso(backoff_until), _fmt_iso(now_dt)),
        )
        self._conn.execute(
            """
            INSERT INTO source_state (
                source_id, host, tier, interval_seconds, events_found_total,
                consecutive_empty, consecutive_failures, consecutive_429,
                last_polled_at, last_status, last_error_code, next_due_at, backoff_until
            ) VALUES (?, ?, 'slow', ?, ?, ?, ?, ?, ?, 'failed', 'rate_limited_429', ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
                host = excluded.host,
                tier = 'slow',
                interval_seconds = excluded.interval_seconds,
                consecutive_failures = excluded.consecutive_failures,
                consecutive_429 = excluded.consecutive_429,
                last_polled_at = excluded.last_polled_at,
                last_status = excluded.last_status,
                last_error_code = excluded.last_error_code,
                next_due_at = excluded.next_due_at,
                backoff_until = excluded.backoff_until
            """,
            (
                source_id,
                clean_host,
                delay_seconds,
                prev.events_found_total if prev else 0,
                prev.consecutive_empty if prev else 0,
                new_failures,
                new_src_429,
                _fmt_iso(now_dt),
                _fmt_iso(backoff_until),
                _fmt_iso(backoff_until),
            ),
        )
        self._conn.commit()
        return SourceScheduleDecision(
            source_id=source_id,
            tier="slow",
            interval_seconds=delay_seconds,
            next_due_at=backoff_until,
            backoff_until=backoff_until,
            reason=f"http_429_backoff_{delay_seconds}s",
        )

    def record_poll_result(
        self,
        source_id: str,
        *,
        host: str,
        status: str,  # "success" | "not_modified" | "failed" | "rate_limited_429"
        events_found: int = 0,
        changed_events: int = 0,
        imminent_booking: bool = False,
        race_weekend_boost: bool = False,
        retry_after_seconds: float | None = None,
        error_code: str | None = None,
        now: datetime | None = None,
    ) -> SourceScheduleDecision:
        """Update per-source adaptive tier, yield counters, and backoff state."""
        now_dt = (now or datetime.now(UTC)).astimezone(UTC)
        clean_host = host.strip().lower()

        if status == "rate_limited_429" or error_code == "rate_limited_429":
            return self.record_rate_limit_429(
                source_id,
                host=clean_host,
                retry_after_seconds=retry_after_seconds,
                now=now_dt,
            )

        prev = self.get_source_state(source_id)
        total_events = (prev.events_found_total if prev else 0) + max(0, events_found)

        if status == "failed":
            new_failures = (prev.consecutive_failures if prev else 0) + 1
            delay = min(MAX_BACKOFF_SECONDS, BASE_ERROR_BACKOFF_SECONDS * (2 ** min(new_failures - 1, 7)))
            backoff_until = now_dt + timedelta(seconds=delay)
            tier = "slow" if new_failures >= 3 else "normal"
            self._conn.execute(
                """
                INSERT INTO source_state (
                    source_id, host, tier, interval_seconds, events_found_total,
                    consecutive_empty, consecutive_failures, consecutive_429,
                    last_polled_at, last_status, last_error_code, next_due_at, backoff_until
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'failed', ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    host = excluded.host,
                    tier = excluded.tier,
                    interval_seconds = excluded.interval_seconds,
                    consecutive_failures = excluded.consecutive_failures,
                    last_polled_at = excluded.last_polled_at,
                    last_status = excluded.last_status,
                    last_error_code = excluded.last_error_code,
                    next_due_at = excluded.next_due_at,
                    backoff_until = excluded.backoff_until
                """,
                (
                    source_id,
                    clean_host,
                    tier,
                    delay,
                    total_events,
                    prev.consecutive_empty if prev else 0,
                    new_failures,
                    prev.consecutive_429 if prev else 0,
                    _fmt_iso(now_dt),
                    error_code or "acquisition_failed",
                    _fmt_iso(backoff_until),
                    _fmt_iso(backoff_until),
                ),
            )
            self._conn.commit()
            return SourceScheduleDecision(
                source_id=source_id,
                tier=tier,
                interval_seconds=delay,
                next_due_at=backoff_until,
                backoff_until=backoff_until,
                reason=f"error_backoff_{delay}s",
            )

        # Successful poll ("success" or "not_modified"): clear host 429 cooldown
        self._conn.execute("DELETE FROM host_backoff WHERE host = ?", (clean_host,))
        is_productive = events_found > 0 or changed_events > 0
        consecutive_empty = 0 if is_productive else (prev.consecutive_empty if prev else 0) + 1

        if race_weekend_boost or imminent_booking:
            tier = "fast"
            interval = FAST_MIN_SECONDS if (race_weekend_boost and imminent_booking) else FAST_DEFAULT_SECONDS
            reason = "fast_imminent_or_race_weekend"
        elif changed_events > 0 or (events_found > 0 and total_events >= 2):
            tier = "fast"
            interval = FAST_DEFAULT_SECONDS if changed_events > 0 else FAST_MAX_SECONDS
            reason = "fast_high_yield_or_changing"
        elif consecutive_empty >= 4:
            tier = "slow"
            scale = min(4, consecutive_empty - 3)  # 6h -> 12h -> 18h -> 24h
            interval = min(SLOW_MAX_SECONDS, SLOW_MIN_SECONDS * scale)
            reason = f"slow_quiet_{consecutive_empty}_empty"
        else:
            tier = "normal"
            interval = NORMAL_DEFAULT_SECONDS if consecutive_empty <= 1 else NORMAL_MAX_SECONDS
            reason = "normal_active"

        next_due = now_dt + timedelta(seconds=interval)
        self._conn.execute(
            """
            INSERT INTO source_state (
                source_id, host, tier, interval_seconds, events_found_total,
                consecutive_empty, consecutive_failures, consecutive_429,
                last_polled_at, last_status, last_error_code, next_due_at, backoff_until
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, NULL, ?, NULL)
            ON CONFLICT(source_id) DO UPDATE SET
                host = excluded.host,
                tier = excluded.tier,
                interval_seconds = excluded.interval_seconds,
                events_found_total = excluded.events_found_total,
                consecutive_empty = excluded.consecutive_empty,
                consecutive_failures = 0,
                consecutive_429 = 0,
                last_polled_at = excluded.last_polled_at,
                last_status = excluded.last_status,
                last_error_code = NULL,
                next_due_at = excluded.next_due_at,
                backoff_until = NULL
            """,
            (
                source_id,
                clean_host,
                tier,
                interval,
                total_events,
                consecutive_empty,
                _fmt_iso(now_dt),
                status,
                _fmt_iso(next_due),
            ),
        )
        self._conn.commit()
        return SourceScheduleDecision(
            source_id=source_id,
            tier=tier,
            interval_seconds=interval,
            next_due_at=next_due,
            backoff_until=None,
            reason=reason,
        )

    def snapshot_summary(self) -> dict[str, Any]:
        rows = self._conn.execute("SELECT tier, last_status FROM source_state").fetchall()
        tiers = {"fast": 0, "normal": 0, "slow": 0}
        statuses: dict[str, int] = {}
        for r in rows:
            t = str(r["tier"])
            if t in tiers:
                tiers[t] += 1
            st = str(r["last_status"] or "unknown")
            statuses[st] = statuses.get(st, 0) + 1
        host_blocks = self._conn.execute("SELECT COUNT(*) FROM host_backoff").fetchone()[0]
        return {
            "tracked_sources": len(rows),
            "tiers": tiers,
            "statuses": statuses,
            "active_host_429_blocks": int(host_blocks),
        }
