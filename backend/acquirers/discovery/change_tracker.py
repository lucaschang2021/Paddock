"""SQLite-backed Continuous Change-Tracking Diff Engine for Paddock Radar.

Persists canonical snapshots of known events in SQLite (`known_events` table) and
detects meaningful field changes across:
  - start_date, end_date, starts_at, time_zone
  - venue, city
  - booking_status (announced / open / waitlist / sold_out / closed / reopened / unknown)
  - booking_url
  - drivers
  - lifecycle (scheduled / postponed / cancelled / completed)

Key guarantees:
  1. Preserves stable `external_key` across revisions so Paddock API updates the
     existing canonical event (revision 1 -> 2 -> 3) with ZERO duplicate events.
  2. Skips no-op re-submissions when the canonical state hash is unchanged.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TRACKED_FIELDS: tuple[str, ...] = (
    "start_date",
    "end_date",
    "starts_at",
    "time_zone",
    "venue",
    "city",
    "booking_status",
    "booking_url",
    "drivers",
    "lifecycle",
)


@dataclass(frozen=True, slots=True)
class TrackedEventState:
    start_date: str | None = None
    end_date: str | None = None
    starts_at: str | None = None
    time_zone: str | None = None
    venue: str | None = None
    city: str | None = None
    booking_status: str = "unknown"
    booking_url: str | None = None
    drivers: tuple[str, ...] = ()
    lifecycle: str = "scheduled"

    def normalized_dict(self) -> dict[str, Any]:
        clean_drivers = sorted({d.strip() for d in self.drivers if d and d.strip()})
        return {
            "start_date": self.start_date.strip() if isinstance(self.start_date, str) and self.start_date.strip() else None,
            "end_date": self.end_date.strip() if isinstance(self.end_date, str) and self.end_date.strip() else None,
            "starts_at": self.starts_at.strip() if isinstance(self.starts_at, str) and self.starts_at.strip() else None,
            "time_zone": self.time_zone.strip() if isinstance(self.time_zone, str) and self.time_zone.strip() else None,
            "venue": self.venue.strip() if isinstance(self.venue, str) and self.venue.strip() else None,
            "city": self.city.strip() if isinstance(self.city, str) and self.city.strip() else None,
            "booking_status": (self.booking_status or "unknown").strip().lower(),
            "booking_url": self.booking_url.strip() if isinstance(self.booking_url, str) and self.booking_url.strip() else None,
            "drivers": clean_drivers,
            "lifecycle": (self.lifecycle or "scheduled").strip().lower(),
        }

    def state_sha256(self) -> str:
        raw = json.dumps(
            self.normalized_dict(),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True, slots=True)
class ChangeDecision:
    canonical_key: str
    external_key: str
    action: str  # "new" | "revision" | "unchanged"
    should_submit: bool
    revision_number: int
    changed_fields: tuple[str, ...]
    diff: dict[str, dict[str, Any]]
    state_sha256: str


def _fmt_iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ChangeTracker:
    """SQLite-backed canonical event snapshot store and diff engine."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> ChangeTracker:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS known_events (
                canonical_key TEXT PRIMARY KEY,
                external_key TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT NOT NULL,
                state_sha256 TEXT NOT NULL,
                state_json TEXT NOT NULL,
                revision_number INTEGER NOT NULL DEFAULT 1,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                last_changed_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def evaluate_event(
        self,
        *,
        canonical_key: str,
        default_external_key: str,
        source_url: str,
        title: str,
        state: TrackedEventState,
        now: datetime | None = None,
    ) -> ChangeDecision:
        """Compare incoming event state against SQLite snapshot and preserve external_key."""
        now_iso = _fmt_iso(now or datetime.now(UTC))
        norm_dict = state.normalized_dict()
        new_sha = state.state_sha256()
        new_json = json.dumps(norm_dict, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

        row = self._conn.execute(
            "SELECT * FROM known_events WHERE canonical_key = ?", (canonical_key,)
        ).fetchone()

        if row is None:
            self._conn.execute(
                """
                INSERT INTO known_events (
                    canonical_key, external_key, source_url, title,
                    state_sha256, state_json, revision_number,
                    first_seen_at, last_seen_at, last_changed_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    canonical_key,
                    default_external_key,
                    source_url,
                    title,
                    new_sha,
                    new_json,
                    now_iso,
                    now_iso,
                    now_iso,
                ),
            )
            self._conn.commit()
            return ChangeDecision(
                canonical_key=canonical_key,
                external_key=default_external_key,
                action="new",
                should_submit=True,
                revision_number=1,
                changed_fields=(),
                diff={},
                state_sha256=new_sha,
            )

        stable_ext_key = str(row["external_key"])
        prev_sha = str(row["state_sha256"])
        prev_rev = int(row["revision_number"])

        if prev_sha == new_sha:
            self._conn.execute(
                "UPDATE known_events SET last_seen_at = ? WHERE canonical_key = ?",
                (now_iso, canonical_key),
            )
            self._conn.commit()
            return ChangeDecision(
                canonical_key=canonical_key,
                external_key=stable_ext_key,
                action="unchanged",
                should_submit=False,
                revision_number=prev_rev,
                changed_fields=(),
                diff={},
                state_sha256=new_sha,
            )

        prev_dict = json.loads(row["state_json"])
        changed: list[str] = []
        diff: dict[str, dict[str, Any]] = {}
        for field_name in TRACKED_FIELDS:
            old_val = prev_dict.get(field_name)
            new_val = norm_dict.get(field_name)
            if old_val != new_val:
                changed.append(field_name)
                diff[field_name] = {"before": old_val, "after": new_val}

        next_rev = prev_rev + 1
        self._conn.execute(
            """
            UPDATE known_events
            SET title = ?, state_sha256 = ?, state_json = ?,
                revision_number = ?, last_seen_at = ?, last_changed_at = ?
            WHERE canonical_key = ?
            """,
            (title, new_sha, new_json, next_rev, now_iso, now_iso, canonical_key),
        )
        self._conn.commit()
        return ChangeDecision(
            canonical_key=canonical_key,
            external_key=stable_ext_key,
            action="revision",
            should_submit=True,
            revision_number=next_rev,
            changed_fields=tuple(changed),
            diff=diff,
            state_sha256=new_sha,
        )

    def snapshot_summary(self) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN revision_number > 1 THEN 1 ELSE 0 END), 0) AS revised FROM known_events"
        ).fetchone()
        return {
            "tracked_events": int(row["total"]) if row else 0,
            "events_with_revisions": int(row["revised"]) if row else 0,
        }
