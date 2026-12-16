"""Transactional PostgreSQL persistence & Event Intelligence orchestration service."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import secrets
from typing import Any, Literal, cast

import structlog
from sqlalchemy import Date, Select, and_, case, cast as sa_cast, func, literal, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from paddock_service import API_VERSION
from paddock_service.auth import ALLOWED_MINT_PRODUCER_SCOPES, AuthenticatedProducer
from paddock_service.intelligence import (
    ALLOWLISTED_OFFICIAL_HOSTS,
    DISCOVERY_GATED_FEEDS,
    REVIEWED_FEEDS,
    SHA256_RE,
    SOURCE_ID_RE,
    ActivityCategory,
    AuthorityTier,
    CandidateEventRecord,
    Coordinates,
    EventFacts,
    EventKind,
    EventLifecycle,
    PaddockDomainError,
    Pricing,
    ResolutionDecision,
    ResolutionState,
    TeamLivery,
    check_corroboration_match,
    compute_advisory_lock_key,
    compute_blocking_lock_namespace,
    compute_request_sha256,
    effective_authority_rank,
    evaluate_automated_trust_gate,
    evaluate_lifecycle_transition,
    evaluate_upstream_failure,
    format_rfc3339,
    hash_producer_token,
    infer_activity_category,
    is_discovery_gated_feed,
    is_social_feed,
    merge_event_facts,
    require_aware_datetime,
    resolve_observation,
    validate_https_url,
    validate_social_source_url,
)
from paddock_service.ios_projection import project_ios_drop_event
from paddock_service.models import (
    EventAliasModel,
    EventModel,
    EventNotificationModel,
    EventRevisionModel,
    ObservationModel,
    ProducerTokenModel,
    ResolutionReviewTaskModel,
    SchedulerRunLogModel,
    SourceCandidateModel,
    SourceFetchFailureModel,
    SourceModel,
    SourceScheduleStateModel,
    SupportingObservationModel,
)
from paddock_service.notifications import (
    ExtendedRevisionFields,
    build_notifications_for_revision,
    extended_fields_changed,
    merge_extended_fields,
    normalize_conflict_evidence,
    normalize_drivers,
    validate_extended_fields,
)
from paddock_service.schemas import (
    AdminBootstrapSourcesResponse,
    AdminMintTokenIn,
    AdminMintTokenResponse,
    AdminRevokeTokenResponse,
    AdminWithdrawEventIn,
    AdminWithdrawEventResponse,
    AttributionWire,
    BookingStatus,
    ConflictEvidenceItem,
    CoordinatesWire,
    EventChangeItemWire,
    EventChangesFeedWire,
    EventNotificationWire,
    EventPageWire,
    EventRevisionPageWire,
    EventRevisionWire,
    EventWire,
    IOSDropEventWire,
    NotificationFeedWire,
    NotificationType,
    ObservationIn,
    PricingWire,
    ProducerRunIn,
    ProducerRunReceipt,
    ReceiptWire,
    ReviewResolveIn,
    ReviewTaskListWire,
    ReviewTaskWire,
    SchedulerHealthWire,
    SourceCandidateListWire,
    SourceCandidateWire,
    SourceHealthItemWire,
    SourceListWire,
    SourceRegistryEntryWire,
)

logger = structlog.get_logger(__name__)


class ServiceError(Exception):
    """Structured HTTP domain/application error."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class EventFilterParams:
    limit: int = 25
    cursor: str | None = None
    kind: EventKind | None = None
    activity_category: ActivityCategory | None = None
    lifecycle: EventLifecycle | None = None
    team: TeamLivery | None = None
    organizer: str | None = None
    parent_event_id: uuid.UUID | None = None
    starts_after: date | None = None
    starts_before: date | None = None
    has_booking: bool | None = None
    updated_since: datetime | None = None


@dataclass(frozen=True, slots=True)
class FetchFailureIsolationReport:
    failure_id: uuid.UUID
    source_id: str
    signal_code: str
    published_events_checked: int
    events_mutated: int
    revisions_created: int


_SENTINEL_DATE = date(9999, 12, 31)
_SENTINEL_INSTANT = datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)
ADMIN_WITHDRAW_DECIDED_BY = "admin-withdraw"
ADMIN_CANCEL_DECIDED_BY = "admin-cancel"
_LIFECYCLE_SORT_RANK: dict[str, int] = {
    EventLifecycle.SCHEDULED.value: 0,
    EventLifecycle.POSTPONED.value: 1,
    EventLifecycle.COMPLETED.value: 2,
    EventLifecycle.CANCELLED.value: 3,
}


@dataclass(frozen=True, slots=True, order=True)
class EventCursorKey:
    """Deterministic keyset cursor matching /v1/events smart ordering."""

    lifecycle_rank: int
    date_null_rank: int
    sort_date: date
    sort_instant: datetime
    event_id: uuid.UUID


def event_sort_key_for_revision(rev: EventRevisionModel) -> EventCursorKey:
    """Compute deterministic smart ordering key for an EventRevisionModel."""
    lc_rank = _LIFECYCLE_SORT_RANK.get(rev.lifecycle, 4)
    has_date = rev.start_date is not None or rev.starts_at is not None
    date_null_rank = 0 if has_date else 1
    if rev.start_date is not None:
        sort_date = rev.start_date
    elif rev.starts_at is not None:
        sort_date = rev.starts_at.astimezone(UTC).date()
    else:
        sort_date = _SENTINEL_DATE
    sort_instant = rev.starts_at.astimezone(UTC) if rev.starts_at is not None else _SENTINEL_INSTANT
    return EventCursorKey(
        lifecycle_rank=lc_rank,
        date_null_rank=date_null_rank,
        sort_date=sort_date,
        sort_instant=sort_instant,
        event_id=rev.event_id,
    )


def _event_order_expressions() -> tuple[Any, Any, Any, Any, Any]:
    """Return SQLAlchemy ORDER BY expressions: scheduled soonest-first -> postponed -> completed/cancelled."""
    lc_expr = case(
        (EventRevisionModel.lifecycle == EventLifecycle.SCHEDULED.value, 0),
        (EventRevisionModel.lifecycle == EventLifecycle.POSTPONED.value, 1),
        (EventRevisionModel.lifecycle == EventLifecycle.COMPLETED.value, 2),
        (EventRevisionModel.lifecycle == EventLifecycle.CANCELLED.value, 3),
        else_=4,
    )
    date_null_expr = case(
        (
            and_(
                EventRevisionModel.start_date.is_(None),
                EventRevisionModel.starts_at.is_(None),
            ),
            1,
        ),
        else_=0,
    )
    utc_starts_date = sa_cast(func.timezone("UTC", EventRevisionModel.starts_at), Date)
    sort_date_expr = func.coalesce(
        EventRevisionModel.start_date,
        utc_starts_date,
        literal(_SENTINEL_DATE),
    )
    sort_instant_expr = func.coalesce(
        EventRevisionModel.starts_at,
        literal(_SENTINEL_INSTANT),
    )
    return lc_expr, date_null_expr, sort_date_expr, sort_instant_expr, EventModel.id


def encode_event_cursor(
    last_event_id: uuid.UUID,
    *,
    rev: EventRevisionModel | None = None,
) -> str:
    if rev is not None:
        key = event_sort_key_for_revision(rev)
        payload: dict[str, Any] = {
            "v": "2.0",
            "lc": key.lifecycle_rank,
            "dn": key.date_null_rank,
            "d": key.sort_date.isoformat(),
            "ts": format_rfc3339(key.sort_instant),
            "id": str(key.event_id),
        }
    else:
        payload = {"v": "1.1", "after": str(last_event_id)}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_event_cursor(cursor: str) -> EventCursorKey | uuid.UUID:
    if not cursor or len(cursor) > 512:
        raise ServiceError(400, "invalid_cursor", "Cursor must be 1..512 characters")
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(decoded, dict):
            raise ValueError("bad cursor")
        version = decoded.get("v")
        if version == "2.0":
            sort_ts = datetime.fromisoformat(str(decoded["ts"]).replace("Z", "+00:00"))
            require_aware_datetime(sort_ts, "cursor.ts")
            return EventCursorKey(
                lifecycle_rank=int(decoded["lc"]),
                date_null_rank=int(decoded["dn"]),
                sort_date=date.fromisoformat(str(decoded["d"])),
                sort_instant=sort_ts.astimezone(UTC),
                event_id=uuid.UUID(str(decoded["id"])),
            )
        if version == "1.1":
            return uuid.UUID(str(decoded["after"]))
        raise ValueError("bad version")
    except (ValueError, KeyError, TypeError, binascii.Error, UnicodeDecodeError, PaddockDomainError) as exc:
        raise ServiceError(400, "invalid_cursor", "Malformed pagination cursor") from exc


def encode_revision_cursor(last_revision: int, order: Literal["asc", "desc"]) -> str:
    raw = json.dumps(
        {"v": "1.1", "order": order, "rev": last_revision}, separators=(",", ":")
    ).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_revision_cursor(cursor: str, expected_order: Literal["asc", "desc"]) -> int:
    if not cursor or len(cursor) > 512:
        raise ServiceError(400, "invalid_cursor", "Cursor must be 1..512 characters")
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if (
            not isinstance(decoded, dict)
            or decoded.get("v") != "1.1"
            or decoded.get("order") != expected_order
        ):
            raise ValueError("bad cursor")
        rev = int(decoded["rev"])
        if rev < 1:
            raise ValueError("rev < 1")
        return rev
    except (ValueError, KeyError, TypeError, binascii.Error, UnicodeDecodeError) as exc:
        raise ServiceError(400, "invalid_cursor", "Malformed revision pagination cursor") from exc


def compute_strong_etag(*parts: object) -> str:
    material = json.dumps(parts, default=str, separators=(",", ":"), sort_keys=True)
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
    return f'"{digest}"'


def if_none_match_hit(header_value: str | None, current_etag: str) -> bool:
    if not header_value:
        return False
    stripped = header_value.strip()
    if stripped == "*":
        return True
    normalized_current = current_etag.removeprefix("W/").strip()
    for token in stripped.split(","):
        candidate = token.strip().removeprefix("W/").strip()
        if candidate == normalized_current:
            return True
    return False


def _model_to_facts(rev: EventRevisionModel) -> EventFacts:
    coords = (
        Coordinates(latitude=rev.latitude, longitude=rev.longitude)
        if rev.latitude is not None and rev.longitude is not None
        else None
    )
    pricing = (
        Pricing(
            amount_min=rev.price_min,
            amount_max=rev.price_max,
            currency=rev.currency,
            display_label=rev.price_label,
        )
        if (
            rev.price_min is not None
            or rev.price_max is not None
            or rev.currency is not None
            or rev.price_label is not None
        )
        else None
    )
    return EventFacts(
        kind=EventKind(rev.kind),
        activity_category=ActivityCategory(rev.activity_category),
        lifecycle=EventLifecycle(rev.lifecycle),
        title=rev.title,
        organizer=rev.organizer,
        team=TeamLivery(rev.team) if rev.team else None,
        location=rev.location,
        start_date=rev.start_date,
        end_date=rev.end_date,
        starts_at=rev.starts_at,
        ends_at=rev.ends_at,
        time_zone=rev.time_zone,
        booking_at=rev.booking_at,
        booking_channel=rev.booking_channel,
        booking_url=rev.booking_url,
        announced_at=rev.announced_at,
        summary=rev.summary,
        cover_title=rev.cover_title,
        edition=rev.edition,
        accent_hex=rev.accent_hex,
        poster_url=rev.poster_url,
        coordinates=coords,
        pricing=pricing,
        parent_event_id=rev.parent_event_id,
    )


def _wire_to_facts(obs_in: ObservationIn) -> EventFacts:
    f = obs_in.facts
    coords = (
        Coordinates(latitude=f.coordinates.latitude, longitude=f.coordinates.longitude)
        if f.coordinates is not None
        else None
    )
    pricing = (
        Pricing(
            amount_min=(
                Decimal(str(f.pricing.amount_min)) if f.pricing.amount_min is not None else None
            ),
            amount_max=(
                Decimal(str(f.pricing.amount_max)) if f.pricing.amount_max is not None else None
            ),
            currency=f.pricing.currency,
            display_label=f.pricing.display_label,
        )
        if f.pricing is not None
        else None
    )
    category = infer_activity_category(f.kind, f.activity_category)
    raw_location = f.location.strip() if f.location else None
    if not raw_location:
        composed = ", ".join(
            part.strip() for part in (f.venue or "", f.region or "") if part and part.strip()
        )
        raw_location = composed or None
    return EventFacts(
        kind=f.kind,
        activity_category=category,
        lifecycle=f.lifecycle,
        title=f.title.strip(),
        organizer=f.organizer.strip() if f.organizer and f.organizer.strip() else f.organizer,
        team=f.team,
        location=raw_location,
        start_date=f.start_date,
        end_date=f.end_date,
        starts_at=f.starts_at,
        ends_at=f.ends_at,
        time_zone=f.time_zone,
        booking_at=f.booking_at,
        booking_channel=f.booking_channel.strip() if f.booking_channel else None,
        booking_url=f.booking_url,
        announced_at=f.announced_at,
        summary=f.summary.strip() if f.summary else None,
        cover_title=f.cover_title.strip() if f.cover_title else None,
        edition=f.edition.strip() if f.edition else None,
        accent_hex=f.accent_hex.upper() if f.accent_hex else None,
        poster_url=f.poster_url,
        coordinates=coords,
        pricing=pricing,
        parent_event_id=f.parent_event_id,
    )


def _build_attributions(
    observations: Sequence[ObservationModel], primary_id: uuid.UUID,
) -> tuple[list[AttributionWire], str | None]:
    """Deduplicate supporting observations by source_id (newest per source) + max verified."""
    if not observations:
        return [], None
    latest_verified = max(obs.observed_at for obs in observations)
    by_source: dict[str, ObservationModel] = {}
    # Equal-time evidence in existing histories must point to the observation
    # chosen for this revision, independently of insertion order and UUIDs.
    for obs in sorted(
        observations,
        key=lambda o: (
            o.observed_at,
            o.id == primary_id,
            o.decided_at or o.received_at,
            o.source_url,
            o.request_sha256,
        ),
    ):
        by_source[obs.source_id] = obs

    ordered = sorted(by_source.values(), key=lambda o: (o.observed_at, o.source_id), reverse=True)
    items = [
        AttributionWire(
            source_id=o.source_id,
            source_url=o.source_url,
            observed_at=format_rfc3339(o.observed_at),
            flowtracer_snapshot_id=o.flowtracer_snapshot_id,
            flowtracer_raw_item_id=o.flowtracer_raw_item_id,
            extractor_version=o.extractor_version,
            quality_score=float(o.quality_score) if o.quality_score is not None else None,
        )
        for o in ordered
    ]
    return items, format_rfc3339(latest_verified)


def _revision_to_event_wire(
    rev: EventRevisionModel,
    observations: Sequence[ObservationModel],
) -> EventWire:
    sources, last_verified_at = _build_attributions(observations, rev.primary_observation_id)
    coords = (
        CoordinatesWire(latitude=rev.latitude, longitude=rev.longitude)
        if rev.latitude is not None and rev.longitude is not None
        else None
    )
    pricing = (
        PricingWire(
            amount_min=float(rev.price_min) if rev.price_min is not None else None,
            amount_max=float(rev.price_max) if rev.price_max is not None else None,
            currency=rev.currency,
            display_label=rev.price_label,
        )
        if (
            rev.price_min is not None
            or rev.price_max is not None
            or rev.currency is not None
            or rev.price_label is not None
        )
        else None
    )
    return EventWire(
        id=rev.event_id,
        revision=rev.revision,
        kind=EventKind(rev.kind),
        activity_category=ActivityCategory(rev.activity_category),
        lifecycle=EventLifecycle(rev.lifecycle),
        booking_status=BookingStatus(rev.booking_status),
        title=rev.title,
        organizer=rev.organizer,
        team=TeamLivery(rev.team) if rev.team else None,
        location=rev.location,
        region=rev.region,
        venue=rev.venue,
        start_date=rev.start_date,
        end_date=rev.end_date,
        starts_at=format_rfc3339(rev.starts_at) if rev.starts_at else None,
        ends_at=format_rfc3339(rev.ends_at) if rev.ends_at else None,
        time_zone=rev.time_zone,
        booking_at=format_rfc3339(rev.booking_at) if rev.booking_at else None,
        booking_channel=rev.booking_channel,
        booking_url=rev.booking_url,
        drivers=list(rev.drivers or []),
        official_announcement_url=rev.official_announcement_url,
        conflict_evidence=[
            ConflictEvidenceItem.model_validate(item) for item in (rev.conflict_evidence or [])
        ],
        announced_at=format_rfc3339(rev.announced_at) if rev.announced_at else None,
        last_verified_at=last_verified_at,
        summary=rev.summary,
        cover_title=rev.cover_title,
        edition=rev.edition,
        accent_hex=rev.accent_hex.strip() if rev.accent_hex else None,
        poster_url=rev.poster_url,
        coordinates=coords,
        pricing=pricing,
        parent_event_id=rev.parent_event_id,
        sources=sources,
    )


def _revision_to_history_wire(
    rev: EventRevisionModel,
    observations: Sequence[ObservationModel],
) -> EventRevisionWire:
    base = _revision_to_event_wire(rev, observations)
    return EventRevisionWire(
        **base.model_dump(),
        published_at=format_rfc3339(rev.published_at),
        decided_by=rev.decided_by,
        reason=rev.reason,
    )


def compute_scheduler_health_summary(
    *,
    src_rows: Sequence[tuple[SourceModel, SourceScheduleStateModel | None]],
    runs_24h: Sequence[SchedulerRunLogModel],
    now_utc: datetime | None = None,
) -> SchedulerHealthWire:
    """Compute honest scheduler health: NEVER 'healthy' if runs_24h == 0 or sources are overdue."""
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    total_runs = len(runs_24h)
    total_304 = sum(1 for r in runs_24h if r.http_304_hits > 0)
    hit_rate = (total_304 / total_runs) if total_runs > 0 else 0.0
    latencies = sorted(r.duration_ms for r in runs_24h if r.duration_ms > 0)
    p50 = latencies[len(latencies) // 2] if latencies else None
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None

    runs_count_by_source: dict[str, int] = {}
    latest_run_by_source: dict[str, SchedulerRunLogModel] = {}
    for run in runs_24h:
        runs_count_by_source[run.source_id] = runs_count_by_source.get(run.source_id, 0) + 1
        prev = latest_run_by_source.get(run.source_id)
        run_ts = run.finished_at or run.started_at
        prev_ts = (prev.finished_at or prev.started_at) if prev is not None else None
        if prev is None or (run_ts is not None and (prev_ts is None or run_ts >= prev_ts)):
            latest_run_by_source[run.source_id] = run

    source_items: list[SourceHealthItemWire] = []
    alerts: list[str] = []
    healthy_cnt = 0
    stale_cnt = 0
    degraded_cnt = 0
    backoff_cnt = 0
    circuit_cnt = 0
    enabled_cnt = 0

    for src, st in src_rows:
        if src.enabled:
            enabled_cnt += 1
        health = st.health_status if st is not None else "healthy"
        interval = st.poll_interval_seconds if st else (src.poll_interval_minutes or 60) * 60
        grace = timedelta(seconds=max(300, interval))
        last_success = st.last_success_at if st else None
        next_run = st.next_run_at if st is not None else None
        latest_run = latest_run_by_source.get(src.id)
        source_runs_24h = runs_count_by_source.get(src.id, 0)
        cp_last_status = (
            str(st.checkpoint.get("last_status"))
            if st is not None and isinstance(st.checkpoint, dict) and st.checkpoint.get("last_status")
            else None
        )
        last_status = latest_run.status if latest_run is not None else cp_last_status
        last_err_code = (
            st.last_error_code
            if st is not None and st.last_error_code
            else (latest_run.error_code if latest_run is not None else None)
        )
        # Never mask an acquisition failure as healthy just because the heartbeat POST returned 202.
        latest_run_failed = bool(
            latest_run is not None
            and (latest_run.status == "failed" or bool(latest_run.error_code))
        )
        if not src.enabled:
            health = "paused"
        elif health == "healthy" and (latest_run_failed or bool(st and st.last_error_code)):
            health = "degraded"
            degraded_cnt += 1
            alerts.append(f"{src.id}: degraded ({last_err_code or 'producer_run_failed'})")
        elif health == "healthy":
            stale_reason: str | None = None
            if last_success is None:
                stale_reason = "never_succeeded"
            elif now - last_success > timedelta(seconds=2 * interval):
                stale_reason = "heartbeat_overdue"
            elif next_run is not None and now > next_run + grace:
                stale_reason = "next_run_overdue"

            if stale_reason is not None:
                health = "stale"
                alerts.append(f"{src.id}: stale ({stale_reason})")
                stale_cnt += 1
            else:
                healthy_cnt += 1
        elif health == "degraded":
            degraded_cnt += 1
            alerts.append(f"{src.id}: degraded ({last_err_code or 'unknown'})")
        elif health == "backoff":
            backoff_cnt += 1
            alerts.append(f"{src.id}: backoff ({last_err_code or 'unknown'})")
        elif health == "circuit_open":
            circuit_cnt += 1
            alerts.append(f"{src.id}: circuit_open ({last_err_code or 'unknown'})")

        source_items.append(
            SourceHealthItemWire(
                source_id=src.id,
                publisher=src.publisher,
                tier=src.tier,
                enabled=src.enabled,
                health_status=health,
                priority=st.priority if st is not None else 50,
                poll_interval_seconds=interval,
                next_run_at=format_rfc3339(st.next_run_at if st is not None else now),
                last_run_at=format_rfc3339(st.last_run_at) if st and st.last_run_at else None,
                last_success_at=(
                    format_rfc3339(st.last_success_at) if st and st.last_success_at else None
                ),
                last_status=last_status,
                last_error_code=last_err_code,
                runs_24h=source_runs_24h,
                consecutive_failures=st.consecutive_failures if st else 0,
                consecutive_unchanged=st.consecutive_unchanged if st else 0,
                requests_used_today=st.requests_used_today if st else 0,
                daily_budget_requests=st.daily_budget_requests if st else 500,
                last_latency_ms=st.last_latency_ms if st else None,
                avg_latency_ms=st.avg_latency_ms if st else None,
                items_discovered_total=st.items_discovered_total if st else 0,
                backoff_until=(
                    format_rfc3339(st.backoff_until) if st and st.backoff_until else None
                ),
                circuit_open_until=(
                    format_rfc3339(st.circuit_open_until)
                    if st and st.circuit_open_until
                    else None
                ),
            )
        )

    if enabled_cnt > 0 and total_runs == 0:
        alerts.append("scheduler: stale (no_runs_24h)")

    overall: Literal["healthy", "stale", "degraded", "idle"]
    if enabled_cnt == 0:
        overall = "idle"
    elif degraded_cnt > 0 or backoff_cnt > 0 or circuit_cnt > 0:
        overall = "degraded"
    elif stale_cnt > 0 or total_runs == 0:
        overall = "stale"
    else:
        overall = "healthy"

    return SchedulerHealthWire(
        status=overall,
        total_sources=len(src_rows),
        enabled_sources=enabled_cnt,
        healthy_sources=healthy_cnt,
        stale_sources=stale_cnt,
        degraded_sources=degraded_cnt,
        backoff_sources=backoff_cnt,
        circuit_open_sources=circuit_cnt,
        total_runs_24h=total_runs,
        http_304_hit_rate=round(hit_rate, 4),
        p50_latency_ms=p50,
        p95_latency_ms=p95,
        alerts=alerts,
        sources=source_items,
    )


@dataclass(frozen=True, slots=True)
class DefaultSourceSpec:
    """Declarative specification for idempotent source registry bootstrap."""

    source_id: str
    publisher: str
    tier: int
    source_type: Literal["url", "rss", "api"]
    recommended_mode: Literal["native_static", "official_json_api", "wp3_dynamic_candidate"]
    allowed_hosts: tuple[str, ...]
    poll_interval_minutes: int
    authority_scope: str
    enabled: bool = True


_OFFICIAL_HOSTS_WITH_WWW: tuple[str, ...] = tuple(
    sorted(
        ALLOWLISTED_OFFICIAL_HOSTS
        | {f"www.{h}" for h in ALLOWLISTED_OFFICIAL_HOSTS if not h.startswith("www.")}
    )
)


DEFAULT_BOOTSTRAP_SOURCES: tuple[DefaultSourceSpec, ...] = (
    # Active pushed/polled producers (enabled=True)
    DefaultSourceSpec(
        source_id="muse-official-cloud",
        publisher="Muse Cloud Official Organizer Connector",
        tier=2,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=_OFFICIAL_HOSTS_WITH_WWW,
        poll_interval_minutes=30,
        authority_scope="Official F1 non-race announcements delivered via Muse Cloud",
        enabled=True,
    ),
    DefaultSourceSpec(
        source_id="muse-instagram-cloud",
        publisher="Muse Cloud Instagram Connector",
        tier=5,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=("www.instagram.com", "instagram.com"),
        poll_interval_minutes=30,
        authority_scope="Instagram scheduled non-race F1 intelligence via Muse Cloud",
        enabled=True,
    ),
    DefaultSourceSpec(
        source_id="muse-xiaohongshu-cloud",
        publisher="Muse Cloud Xiaohongshu Connector",
        tier=5,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=("www.xiaohongshu.com", "xiaohongshu.com"),
        poll_interval_minutes=30,
        authority_scope="Xiaohongshu non-race F1 intelligence via Muse Cloud",
        enabled=True,
    ),
    DefaultSourceSpec(
        source_id="muse-douyin-cloud",
        publisher="Muse Cloud Douyin Connector",
        tier=5,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=("www.douyin.com", "douyin.com"),
        poll_interval_minutes=30,
        authority_scope="Douyin non-race F1 intelligence via Muse Cloud",
        enabled=True,
    ),
    DefaultSourceSpec(
        source_id="muse-threads-cloud",
        publisher="Muse Cloud Threads Connector",
        tier=5,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=("www.threads.com", "threads.com", "www.threads.net", "threads.net"),
        poll_interval_minutes=30,
        authority_scope="Threads non-race F1 intelligence via Muse Cloud",
        enabled=True,
    ),
    DefaultSourceSpec(
        source_id="paddock-official-web-radar",
        publisher="Paddock Official Web Radar",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=_OFFICIAL_HOSTS_WITH_WWW,
        poll_interval_minutes=30,
        authority_scope="Verified first-party official F1, team, circuit & ticketing web polls",
        enabled=True,
    ),
    DefaultSourceSpec(
        source_id="paddock-news-rss-radar",
        publisher="Paddock Live News RSS Radar",
        tier=3,
        source_type="rss",
        recommended_mode="native_static",
        allowed_hosts=("*",),
        poll_interval_minutes=30,
        authority_scope="Discovery-gated active open-web news RSS for global F1 non-race events",
        enabled=True,
    ),
    # Passive catalog seeds (enabled=False by default; polled via paddock-official-web-radar
    # unless explicitly enabled for standalone run_scheduler.py workers)
    DefaultSourceSpec(
        source_id="fia-official",
        publisher="FIA Official",
        tier=1,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.fia.com", "fia.com"),
        poll_interval_minutes=120,
        authority_scope="FIA Formula One World Championship calendar and official notices",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="f1-official-web",
        publisher="Formula 1 Official",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.formula1.com", "formula1.com"),
        poll_interval_minutes=60,
        authority_scope="Official Formula 1 news, fan zones, and activations",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="f1-exhibition-official",
        publisher="The Formula 1 Exhibition",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("f1exhibition.com", "www.f1exhibition.com", "feverup.com", "www.feverup.com"),
        poll_interval_minutes=60,
        authority_scope="Official Formula 1 Exhibition global touring stops and tickets",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="f1-arcade-official",
        publisher="F1 Arcade",
        tier=5,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("f1arcade.com", "www.f1arcade.com"),
        poll_interval_minutes=60,
        authority_scope="F1 Arcade watch parties and venue activations",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="silverstone-official",
        publisher="Silverstone Circuit",
        tier=3,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.silverstone.co.uk", "silverstone.co.uk"),
        poll_interval_minutes=60,
        authority_scope="Silverstone Circuit and Museum non-race exhibitions and events",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="mclaren-official",
        publisher="McLaren Racing",
        tier=4,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.mclaren.com", "mclaren.com"),
        poll_interval_minutes=60,
        authority_scope="McLaren Racing Club and fan activations",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="ferrari-official",
        publisher="Scuderia Ferrari",
        tier=4,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.ferrari.com", "ferrari.com"),
        poll_interval_minutes=60,
        authority_scope="Scuderia Ferrari fan events, exhibitions, and museum activities",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="mercedes-f1-official",
        publisher="Mercedes-AMG PETRONAS F1 Team",
        tier=4,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.mercedesamgf1.com", "mercedesamgf1.com"),
        poll_interval_minutes=60,
        authority_scope="Mercedes-AMG F1 fan events and brand activations",
        enabled=False,
    ),
    DefaultSourceSpec(
        source_id="redbull-racing-official",
        publisher="Oracle Red Bull Racing",
        tier=4,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=("www.redbullracing.com", "redbullracing.com", "www.redbull.com"),
        poll_interval_minutes=60,
        authority_scope="Red Bull Racing showruns, fan zones, and pop-ups",
        enabled=False,
    ),
)


def merge_corroborated_extended_fields(
    *,
    existing: ExtendedRevisionFields,
    incoming: ExtendedRevisionFields,
) -> ExtendedRevisionFields:
    """Merge extended fields across corroborated quarantined + incoming observations (newer non-null wins)."""
    next_booking = (
        incoming.booking_status
        if incoming.booking_status is not BookingStatus.UNKNOWN
        else existing.booking_status
    )
    next_official_url = incoming.official_announcement_url or existing.official_announcement_url
    next_region = incoming.region or existing.region
    next_venue = incoming.venue or existing.venue
    merged_drivers = normalize_drivers([*existing.drivers, *incoming.drivers])
    merged_evidence = normalize_conflict_evidence(
        [*existing.conflict_evidence, *incoming.conflict_evidence]
    )
    return ExtendedRevisionFields(
        booking_status=next_booking,
        drivers=merged_drivers,
        official_announcement_url=next_official_url,
        region=next_region,
        venue=next_venue,
        conflict_evidence=merged_evidence,
    )


@dataclass(frozen=True, slots=True)
class BootstrapSourcesResult:
    created: tuple[str, ...]
    updated: tuple[str, ...]
    existing: tuple[str, ...]
    enabled_sources: tuple[str, ...] = ()


_ALLOWED_REVIEW_OVERRIDE_FIELDS: frozenset[str] = frozenset(
    {
        "title",
        "organizer",
        "location",
        "venue",
        "region",
        "start_date",
        "end_date",
        "starts_at",
        "ends_at",
        "time_zone",
        "lifecycle",
        "booking_status",
        "booking_url",
        "booking_channel",
        "official_announcement_url",
        "summary",
        "date_unknown",
    }
)


def _apply_review_overrides(
    base_facts: EventFacts,
    base_ext: ExtendedRevisionFields,
    overrides: Mapping[str, Any] | None,
) -> tuple[EventFacts, ExtendedRevisionFields]:
    """Validate and apply explicit reviewer overrides against strict field allowlist."""
    if not overrides:
        return base_facts, base_ext

    unknown = sorted(set(overrides.keys()) - _ALLOWED_REVIEW_OVERRIDE_FIELDS)
    if unknown:
        raise ServiceError(
            422,
            "invalid_override_field",
            f"Unsupported override field(s): {', '.join(unknown)}",
        )

    facts_kwargs: dict[str, Any] = {}
    ext_booking = base_ext.booking_status
    ext_official_url = base_ext.official_announcement_url
    ext_region = base_ext.region
    ext_venue = base_ext.venue

    try:
        if overrides.get("date_unknown") is True:
            if any(
                overrides.get(k) is not None for k in ("start_date", "end_date", "starts_at", "ends_at")
            ):
                raise PaddockDomainError(
                    "date_unknown=True cannot be combined with explicit dates",
                    code="contradictory_unknown_date",
                )
            facts_kwargs.update(
                {"start_date": None, "end_date": None, "starts_at": None, "ends_at": None}
            )
        elif "date_unknown" in overrides and not isinstance(overrides["date_unknown"], bool):
            raise PaddockDomainError("date_unknown must be a boolean", code="invalid_override_value")

        for text_field in ("title", "organizer", "location", "booking_channel", "summary", "time_zone"):
            if text_field in overrides:
                val = overrides[text_field]
                if val is None:
                    if text_field == "title":
                        raise PaddockDomainError("title cannot be null", code="bad_title")
                    facts_kwargs[text_field] = None
                elif isinstance(val, str):
                    facts_kwargs[text_field] = val.strip() or None
                else:
                    raise PaddockDomainError(
                        f"{text_field} must be a string", code="invalid_override_value"
                    )

        if "booking_url" in overrides:
            val = overrides["booking_url"]
            if val is None:
                facts_kwargs["booking_url"] = None
            elif isinstance(val, str):
                facts_kwargs["booking_url"] = val.strip() or None
            else:
                raise PaddockDomainError("booking_url must be a string", code="invalid_override_value")

        for date_field in ("start_date", "end_date"):
            if date_field in overrides and overrides.get("date_unknown") is not True:
                val = overrides[date_field]
                if val is None:
                    facts_kwargs[date_field] = None
                elif isinstance(val, date) and not isinstance(val, datetime):
                    facts_kwargs[date_field] = val
                elif isinstance(val, str):
                    facts_kwargs[date_field] = date.fromisoformat(val)
                else:
                    raise PaddockDomainError(
                        f"{date_field} must be ISO YYYY-MM-DD", code="bad_dates"
                    )

        for dt_field in ("starts_at", "ends_at"):
            if dt_field in overrides and overrides.get("date_unknown") is not True:
                val = overrides[dt_field]
                if val is None:
                    facts_kwargs[dt_field] = None
                elif isinstance(val, datetime):
                    facts_kwargs[dt_field] = val
                elif isinstance(val, str):
                    facts_kwargs[dt_field] = datetime.fromisoformat(val.replace("Z", "+00:00"))
                else:
                    raise PaddockDomainError(
                        f"{dt_field} must be an ISO-8601 timestamp", code="bad_datetime"
                    )

        if "lifecycle" in overrides:
            facts_kwargs["lifecycle"] = EventLifecycle(str(overrides["lifecycle"]))
        if "booking_status" in overrides:
            ext_booking = BookingStatus(str(overrides["booking_status"]))
        if "official_announcement_url" in overrides:
            val = overrides["official_announcement_url"]
            ext_official_url = None if val is None else str(val)
        if "region" in overrides:
            val = overrides["region"]
            ext_region = None if val is None else str(val)
        if "venue" in overrides:
            val = overrides["venue"]
            ext_venue = None if val is None else str(val)

        next_facts = replace(base_facts, **facts_kwargs) if facts_kwargs else base_facts
        next_ext = validate_extended_fields(
            booking_status=ext_booking,
            drivers=base_ext.drivers,
            official_announcement_url=ext_official_url,
            region=ext_region,
            venue=ext_venue,
            conflict_evidence=base_ext.conflict_evidence,
        )
        return next_facts, next_ext
    except (ValueError, PaddockDomainError) as exc:
        code = exc.code if isinstance(exc, PaddockDomainError) else "invalid_override_value"
        msg = exc.message if isinstance(exc, PaddockDomainError) else str(exc)
        raise ServiceError(422, code, msg) from exc


def enforce_gated_create_guard(
    *,
    source_id: str,
    decision: ResolutionDecision,
    editorial_approval: bool,
    effective_official_url_verified: bool,
    has_corroborating_quarantined: bool,
    trust_reason: str = "",
) -> ResolutionDecision:
    """Prevent existing published events from acting as a passport to `create_event`."""
    requires_gate = is_social_feed(source_id) or is_discovery_gated_feed(source_id)
    verified_url_authorized = effective_official_url_verified and (
        not trust_reason or trust_reason.endswith("_verified_official_url")
    )
    standalone_authorized = bool(
        editorial_approval or verified_url_authorized or has_corroborating_quarantined
    )
    if (
        requires_gate
        and decision.state is ResolutionState.APPLIED
        and decision.action == "create_event"
        and not standalone_authorized
    ):
        conflict_code = (
            "unverified_discovery_source"
            if is_discovery_gated_feed(source_id)
            else "unverified_secondary_source"
        )
        return ResolutionDecision(
            state=ResolutionState.NEEDS_REVIEW,
            action="review",
            matched_event_id=None,
            next_revision=None,
            merged_facts=None,
            link_new_alias=False,
            candidate_event_ids=decision.candidate_event_ids,
            conflict_code=conflict_code,
            reason=(
                "Gated observation matched an existing event loosely for corroboration "
                "but did not merge into it; standalone event creation requires official "
                "verification, multi-source quarantined corroboration, or editorial approval"
            ),
        )
    return decision


class PaddockService:
    """Core application service executing against real PostgreSQL 16."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def check_readiness(self, expected_head: str) -> tuple[bool, str, str | None]:
        """Verify PostgreSQL `SELECT 1`, `paddock` schema presence, and Alembic head."""
        try:
            await self.session.execute(text("SELECT 1"))
            reg = await self.session.execute(text("SELECT to_regclass('paddock.event')"))
            if reg.scalar_one_or_none() is None:
                return False, "ok", None
            paddock_ver_tbl = (
                await self.session.execute(text("SELECT to_regclass('paddock.alembic_version')"))
            ).scalar_one_or_none()
            ver_query = (
                "SELECT version_num FROM paddock.alembic_version LIMIT 1"
                if paddock_ver_tbl is not None
                else "SELECT version_num FROM public.alembic_version LIMIT 1"
            )
            ver_res = await self.session.execute(text(ver_query))
            current_head = ver_res.scalar_one_or_none()
            head_str = str(current_head) if current_head is not None else None
            return head_str == expected_head, "ok", head_str
        except Exception as exc:
            logger.warning("readiness_probe_failed", error=str(exc))
            return False, "error", None

    async def list_sources(
        self, *, tier: int | None = None, enabled_only: bool = False
    ) -> SourceListWire:
        stmt: Select[tuple[SourceModel]] = select(SourceModel).order_by(
            SourceModel.tier.asc(), SourceModel.id.asc()
        )
        if tier is not None:
            stmt = stmt.where(SourceModel.tier == tier)
        if enabled_only:
            stmt = stmt.where(SourceModel.enabled.is_(True))
        rows = (await self.session.execute(stmt)).scalars().all()
        return SourceListWire(
            items=[
                SourceRegistryEntryWire(
                    source_id=r.id,
                    publisher=r.publisher,
                    tier=r.tier,
                    source_type=cast(Literal["url", "rss", "api"], r.source_type),
                    recommended_mode=cast(
                        Literal["native_static", "official_json_api", "wp3_dynamic_candidate"]
                        | None,
                        r.recommended_mode,
                    ),
                    allowed_hosts=list(r.allowed_hosts),
                    poll_interval_minutes=r.poll_interval_minutes,
                    authority_scope=r.authority_scope,
                    enabled=r.enabled,
                )
                for r in rows
            ]
        )

    async def _load_supporting_map(
        self, keys: Sequence[tuple[uuid.UUID, int]]
    ) -> dict[tuple[uuid.UUID, int], list[ObservationModel]]:
        if not keys:
            return {}
        event_ids = list({eid for eid, _ in keys})
        stmt = (
            select(
                SupportingObservationModel.event_id,
                SupportingObservationModel.revision,
                ObservationModel,
            )
            .join(
                ObservationModel,
                ObservationModel.id == SupportingObservationModel.observation_id,
            )
            .where(SupportingObservationModel.event_id.in_(event_ids))
        )
        rows = (await self.session.execute(stmt)).all()
        target_set = set(keys)
        grouped: dict[tuple[uuid.UUID, int], list[ObservationModel]] = {k: [] for k in keys}
        for eid, rev_num, obs in rows:
            pair = (eid, rev_num)
            if pair in target_set:
                grouped[pair].append(obs)
        return grouped

    async def list_events(self, params: EventFilterParams) -> tuple[EventPageWire, str]:
        after_cursor = decode_event_cursor(params.cursor) if params.cursor else None
        lc_expr, date_null_expr, sort_date_expr, sort_instant_expr, id_expr = (
            _event_order_expressions()
        )

        stmt = (
            select(EventRevisionModel)
            .join(
                EventModel,
                and_(
                    EventModel.id == EventRevisionModel.event_id,
                    EventModel.current_revision == EventRevisionModel.revision,
                ),
            )
            .where(EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY)
            .order_by(
                lc_expr.asc(),
                date_null_expr.asc(),
                sort_date_expr.asc(),
                sort_instant_expr.asc(),
                id_expr.asc(),
            )
        )

        if isinstance(after_cursor, EventCursorKey):
            stmt = stmt.where(
                tuple_(lc_expr, date_null_expr, sort_date_expr, sort_instant_expr, id_expr)
                > (
                    after_cursor.lifecycle_rank,
                    after_cursor.date_null_rank,
                    after_cursor.sort_date,
                    after_cursor.sort_instant,
                    after_cursor.event_id,
                )
            )
        elif isinstance(after_cursor, uuid.UUID):
            stmt = stmt.where(EventModel.id > after_cursor)
        if params.kind is not None:
            stmt = stmt.where(EventRevisionModel.kind == params.kind.value)
        if params.activity_category is not None:
            stmt = stmt.where(
                EventRevisionModel.activity_category == params.activity_category.value
            )
        if params.lifecycle is not None:
            stmt = stmt.where(EventRevisionModel.lifecycle == params.lifecycle.value)
        if params.team is not None:
            stmt = stmt.where(EventRevisionModel.team == params.team.value)
        if params.organizer is not None:
            needle = params.organizer.strip()
            stmt = stmt.where(EventRevisionModel.organizer.ilike(f"%{needle}%"))
        if params.parent_event_id is not None:
            stmt = stmt.where(EventRevisionModel.parent_event_id == params.parent_event_id)
        if params.starts_after is not None:
            stmt = stmt.where(
                func.coalesce(EventRevisionModel.end_date, EventRevisionModel.start_date)
                >= params.starts_after
            )
        if params.starts_before is not None:
            stmt = stmt.where(EventRevisionModel.start_date <= params.starts_before)
        if params.has_booking is True:
            stmt = stmt.where(
                or_(
                    EventRevisionModel.booking_at.is_not(None),
                    EventRevisionModel.booking_url.is_not(None),
                    EventRevisionModel.booking_channel.is_not(None),
                )
            )
        elif params.has_booking is False:
            stmt = stmt.where(
                and_(
                    EventRevisionModel.booking_at.is_(None),
                    EventRevisionModel.booking_url.is_(None),
                    EventRevisionModel.booking_channel.is_(None),
                )
            )
        if params.updated_since is not None:
            require_aware_datetime(params.updated_since, "updated_since")
            verified_subq = (
                select(func.max(ObservationModel.observed_at))
                .join(
                    SupportingObservationModel,
                    SupportingObservationModel.observation_id == ObservationModel.id,
                )
                .where(
                    and_(
                        SupportingObservationModel.event_id == EventRevisionModel.event_id,
                        SupportingObservationModel.revision == EventRevisionModel.revision,
                    )
                )
                .correlate(EventRevisionModel)
                .scalar_subquery()
            )
            stmt = stmt.where(
                or_(
                    EventRevisionModel.published_at >= params.updated_since,
                    verified_subq >= params.updated_since,
                )
            )

        stmt = stmt.limit(params.limit + 1)
        revs = list((await self.session.execute(stmt)).scalars().all())

        has_more = len(revs) > params.limit
        page_revs = revs[: params.limit]
        next_cursor = (
            encode_event_cursor(page_revs[-1].event_id, rev=page_revs[-1])
            if has_more and page_revs
            else None
        )

        obs_map = await self._load_supporting_map([(r.event_id, r.revision) for r in page_revs])
        items = [
            _revision_to_event_wire(r, obs_map.get((r.event_id, r.revision), [])) for r in page_revs
        ]
        etag = compute_strong_etag(
            API_VERSION,
            "list_events",
            params.limit,
            params.cursor,
            params.kind,
            params.activity_category,
            params.lifecycle,
            params.team,
            params.organizer,
            params.parent_event_id,
            params.starts_after,
            params.starts_before,
            params.has_booking,
            params.updated_since,
            [(str(i.id), i.revision, i.last_verified_at, len(i.sources)) for i in items],
            next_cursor,
        )
        return EventPageWire(items=items, next_cursor=next_cursor), etag

    async def get_event(self, event_id: uuid.UUID) -> tuple[EventWire, str]:
        stmt = (
            select(EventRevisionModel)
            .join(
                EventModel,
                and_(
                    EventModel.id == EventRevisionModel.event_id,
                    EventModel.current_revision == EventRevisionModel.revision,
                ),
            )
            .where(EventModel.id == event_id)
        )
        rev = (await self.session.execute(stmt)).scalar_one_or_none()
        if rev is None:
            raise ServiceError(404, "event_not_found", f"Event '{event_id}' not found")
        if rev.decided_by == ADMIN_WITHDRAW_DECIDED_BY:
            raise ServiceError(404, "event_withdrawn", f"Event '{event_id}' has been withdrawn")

        obs_map = await self._load_supporting_map([(rev.event_id, rev.revision)])
        wire = _revision_to_event_wire(rev, obs_map.get((rev.event_id, rev.revision), []))
        etag = compute_strong_etag(
            API_VERSION,
            "get_event",
            str(wire.id),
            wire.revision,
            wire.last_verified_at,
            len(wire.sources),
        )
        return wire, etag

    async def list_event_revisions(
        self,
        event_id: uuid.UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        order: Literal["asc", "desc"] = "asc",
    ) -> EventRevisionPageWire:
        ev = (
            await self.session.execute(select(EventModel).where(EventModel.id == event_id))
        ).scalar_one_or_none()
        if ev is None:
            raise ServiceError(404, "event_not_found", f"Event '{event_id}' not found")

        boundary_rev = decode_revision_cursor(cursor, order) if cursor else None
        stmt = select(EventRevisionModel).where(EventRevisionModel.event_id == event_id)
        if order == "asc":
            if boundary_rev is not None:
                stmt = stmt.where(EventRevisionModel.revision > boundary_rev)
            stmt = stmt.order_by(EventRevisionModel.revision.asc())
        else:
            if boundary_rev is not None:
                stmt = stmt.where(EventRevisionModel.revision < boundary_rev)
            stmt = stmt.order_by(EventRevisionModel.revision.desc())

        stmt = stmt.limit(limit + 1)
        revs = list((await self.session.execute(stmt)).scalars().all())
        has_more = len(revs) > limit
        page_revs = revs[:limit]
        next_cursor = (
            encode_revision_cursor(page_revs[-1].revision, order)
            if has_more and page_revs
            else None
        )

        obs_map = await self._load_supporting_map([(r.event_id, r.revision) for r in page_revs])
        items = [
            _revision_to_history_wire(r, obs_map.get((r.event_id, r.revision), []))
            for r in page_revs
        ]
        return EventRevisionPageWire(
            event_id=event_id,
            current_revision=ev.current_revision,
            items=items,
            next_cursor=next_cursor,
        )

    async def list_ios_drop_events(
        self,
        *,
        limit: int = 100,
        activity_category: ActivityCategory | None = None,
        non_race_only: bool = False,
        preserve_null_team: bool = False,
    ) -> tuple[list[IOSDropEventWire], str]:
        lc_expr, date_null_expr, sort_date_expr, sort_instant_expr, id_expr = (
            _event_order_expressions()
        )
        stmt = (
            select(EventRevisionModel)
            .join(
                EventModel,
                and_(
                    EventModel.id == EventRevisionModel.event_id,
                    EventModel.current_revision == EventRevisionModel.revision,
                ),
            )
            .where(EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY)
            .order_by(
                lc_expr.asc(),
                date_null_expr.asc(),
                sort_date_expr.asc(),
                sort_instant_expr.asc(),
                id_expr.asc(),
            )
        )
        if activity_category is not None:
            stmt = stmt.where(EventRevisionModel.activity_category == activity_category.value)
        if non_race_only:
            stmt = stmt.where(EventRevisionModel.kind != EventKind.RACE_WEEKEND.value)
        stmt = stmt.limit(limit)

        revs = list((await self.session.execute(stmt)).scalars().all())
        obs_map = await self._load_supporting_map([(r.event_id, r.revision) for r in revs])
        projected = [
            project_ios_drop_event(
                r,
                obs_map.get((r.event_id, r.revision), []),
                preserve_null_team=preserve_null_team,
            )
            for r in revs
        ]
        etag = compute_strong_etag(
            API_VERSION,
            "ios_drop_events",
            limit,
            activity_category,
            non_race_only,
            preserve_null_team,
            [
                (
                    str(item.id),
                    item.revision,
                    item.attributions[0].observedAt if item.attributions else "",
                )
                for item in projected
            ],
        )
        return projected, etag

    async def list_notifications(
        self,
        *,
        since_seq: int = 0,
        types: Sequence[NotificationType] | None = None,
        event_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> tuple[NotificationFeedWire, str]:
        """Return monotonic event notifications strictly ordered by seq ASC."""
        stmt = (
            select(EventNotificationModel)
            .where(EventNotificationModel.seq > since_seq)
            .order_by(EventNotificationModel.seq.asc())
        )
        if types:
            stmt = stmt.where(
                EventNotificationModel.notification_type.in_([t.value for t in types])
            )
        if event_id is not None:
            stmt = stmt.where(EventNotificationModel.event_id == event_id)
        stmt = stmt.limit(limit + 1)

        rows = list((await self.session.execute(stmt)).scalars().all())
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_seq = page_rows[-1].seq if page_rows else since_seq
        items = [
            EventNotificationWire(
                seq=r.seq,
                notification_id=r.notification_id,
                event_id=r.event_id,
                revision=r.revision,
                notification_type=NotificationType(r.notification_type),
                previous_lifecycle=(
                    EventLifecycle(r.previous_lifecycle) if r.previous_lifecycle else None
                ),
                new_lifecycle=EventLifecycle(r.new_lifecycle),
                previous_booking_status=(
                    BookingStatus(r.previous_booking_status)
                    if r.previous_booking_status
                    else None
                ),
                new_booking_status=BookingStatus(r.new_booking_status),
                summary=r.summary,
                payload=dict(r.payload or {}),
                created_at=format_rfc3339(r.created_at),
            )
            for r in page_rows
        ]
        etag = compute_strong_etag(
            API_VERSION,
            "notifications",
            since_seq,
            [t.value for t in types] if types else [],
            str(event_id) if event_id else None,
            limit,
            next_seq,
            [(i.seq, str(i.notification_id)) for i in items],
        )
        return NotificationFeedWire(items=items, next_seq=next_seq, has_more=has_more), etag

    async def list_event_changes(
        self,
        *,
        since_seq: int = 0,
        limit: int = 50,
    ) -> tuple[EventChangesFeedWire, str]:
        """Return monotonic incremental event snapshots + current `head_seq` for O(delta) iOS sync."""
        head_seq = int(
            (
                await self.session.scalar(
                    select(func.coalesce(func.max(EventNotificationModel.seq), 0))
                )
            )
            or 0
        )
        stmt = (
            select(EventNotificationModel)
            .where(EventNotificationModel.seq > since_seq)
            .order_by(EventNotificationModel.seq.asc())
            .limit(limit + 1)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_seq = page_rows[-1].seq if page_rows else since_seq

        if not page_rows:
            etag = compute_strong_etag(
                API_VERSION, "event_changes", since_seq, limit, next_seq, head_seq
            )
            return (
                EventChangesFeedWire(
                    items=[], next_seq=next_seq, head_seq=head_seq, has_more=False
                ),
                etag,
            )

        # Deduplicate multiple notifications in the same window to the latest seq per event
        latest_by_event: dict[uuid.UUID, EventNotificationModel] = {}
        for row in page_rows:
            latest_by_event[row.event_id] = row
        ordered_notifs = sorted(latest_by_event.values(), key=lambda r: r.seq)
        event_ids = [r.event_id for r in ordered_notifs]

        revs = list(
            (
                await self.session.execute(
                    select(EventRevisionModel)
                    .join(
                        EventModel,
                        and_(
                            EventModel.id == EventRevisionModel.event_id,
                            EventModel.current_revision == EventRevisionModel.revision,
                        ),
                    )
                    .where(EventModel.id.in_(event_ids))
                )
            )
            .scalars()
            .all()
        )
        rev_by_event = {r.event_id: r for r in revs}
        obs_map = await self._load_supporting_map([(r.event_id, r.revision) for r in revs])

        items: list[EventChangeItemWire] = []
        for notif in ordered_notifs:
            rev = rev_by_event.get(notif.event_id)
            if rev is None:
                continue
            wire = _revision_to_event_wire(rev, obs_map.get((rev.event_id, rev.revision), []))
            items.append(
                EventChangeItemWire(
                    seq=notif.seq,
                    notification_type=NotificationType(notif.notification_type),
                    changed_at=format_rfc3339(notif.created_at),
                    event=wire,
                )
            )

        etag = compute_strong_etag(
            API_VERSION,
            "event_changes",
            since_seq,
            limit,
            next_seq,
            head_seq,
            [(i.seq, str(i.event.id), i.event.revision) for i in items],
        )
        return (
            EventChangesFeedWire(
                items=items, next_seq=next_seq, head_seq=head_seq, has_more=has_more
            ),
            etag,
        )

    async def get_scheduler_health(self, *, now: datetime | None = None) -> SchedulerHealthWire:
        """Compute honest per-source scheduler health, 304 hit rate, and P50/P95 latency."""
        now_utc = (now or datetime.now(UTC)).astimezone(UTC)
        src_rows = (
            await self.session.execute(
                select(SourceModel, SourceScheduleStateModel)
                .outerjoin(
                    SourceScheduleStateModel,
                    SourceScheduleStateModel.source_id == SourceModel.id,
                )
                .order_by(SourceModel.tier.asc(), SourceModel.id.asc())
            )
        ).all()

        cutoff = now_utc - timedelta(hours=24)
        runs = list(
            (
                await self.session.execute(
                    select(SchedulerRunLogModel).where(SchedulerRunLogModel.started_at >= cutoff)
                )
            )
            .scalars()
            .all()
        )
        return compute_scheduler_health_summary(src_rows=src_rows, runs_24h=runs, now_utc=now_utc)

    async def list_source_candidates(
        self,
        *,
        verification_status: str | None = None,
        platform: str | None = None,
        limit: int = 100,
    ) -> SourceCandidateListWire:
        """Read-only view of WP-3 self-growing source candidates."""
        stmt = select(SourceCandidateModel).order_by(
            SourceCandidateModel.created_at.desc(),
            SourceCandidateModel.candidate_id.asc(),
        )
        if verification_status:
            stmt = stmt.where(SourceCandidateModel.verification_status == verification_status)
        if platform:
            stmt = stmt.where(SourceCandidateModel.platform == platform)
        stmt = stmt.limit(limit)
        rows = list((await self.session.execute(stmt)).scalars().all())
        return SourceCandidateListWire(
            items=[
                SourceCandidateWire(
                    candidate_id=r.candidate_id,
                    url=r.url,
                    handle=r.handle,
                    platform=r.platform,
                    discovered_from_event_id=r.discovered_from_event_id,
                    discovered_organizer=r.discovered_organizer,
                    verification_status=r.verification_status,
                    http_status=r.http_status,
                    robots_allowed=r.robots_allowed,
                    quality_score=float(r.quality_score) if r.quality_score is not None else None,
                    stability_checks_passed=r.stability_checks_passed,
                    promoted_source_id=r.promoted_source_id,
                    rejection_reason=r.rejection_reason,
                    verified_at=format_rfc3339(r.verified_at) if r.verified_at else None,
                    created_at=format_rfc3339(r.created_at),
                )
                for r in rows
            ],
            total=len(rows),
        )

    async def get_observation_receipt(
        self,
        *,
        producer: AuthenticatedProducer,
        observation_id: uuid.UUID,
    ) -> ReceiptWire:
        """Return receipt strictly scoped to the producer's enabled source(s), else 404."""
        obs = (
            await self.session.execute(
                select(ObservationModel).where(ObservationModel.id == observation_id)
            )
        ).scalar_one_or_none()
        if obs is None or not producer.can_read_source(obs.source_id):
            raise ServiceError(
                404,
                "observation_not_found",
                f"Observation '{observation_id}' not found in caller scope",
            )
        review_task_id: uuid.UUID | None = None
        if obs.state == ResolutionState.NEEDS_REVIEW.value:
            rt = (
                await self.session.execute(
                    select(ResolutionReviewTaskModel.id).where(
                        ResolutionReviewTaskModel.observation_id == obs.id
                    )
                )
            ).scalar_one_or_none()
            review_task_id = rt
        await self.session.commit()
        return ReceiptWire(
            observation_id=obs.id,
            state=ResolutionState(obs.state),
            event_id=obs.event_id,
            review_task_id=review_task_id,
        )

    async def submit_producer_run(
        self,
        *,
        producer: AuthenticatedProducer,
        idempotency_key: str,
        raw_payload: Mapping[str, Any],
        run_in: ProducerRunIn,
    ) -> ProducerRunReceipt:
        """Persist idempotent external producer run heartbeat without creating fake events."""
        source = producer.authorize_write(run_in.source_id, required_scope="runs:write")
        request_sha256 = compute_request_sha256(raw_payload)

        run_lock = compute_advisory_lock_key(f"paddock:run-idem:{source.id}:{idempotency_key}")
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": run_lock})

        existing_run = (
            await self.session.execute(
                select(SchedulerRunLogModel).where(
                    and_(
                        SchedulerRunLogModel.source_id == source.id,
                        SchedulerRunLogModel.idempotency_key == idempotency_key,
                    )
                )
            )
        ).scalar_one_or_none()
        if existing_run is not None:
            if existing_run.request_sha256 is not None and (
                existing_run.request_sha256 != request_sha256
            ):
                raise ServiceError(
                    409,
                    "idempotency_conflict",
                    f"Idempotency-Key '{idempotency_key}' already used with a different payload",
                )
            await self.session.commit()
            return self._run_model_to_receipt(existing_run)

        now_utc = datetime.now(UTC)
        try:
            require_aware_datetime(run_in.started_at, "started_at")
            require_aware_datetime(run_in.finished_at, "finished_at")
        except PaddockDomainError as exc:
            raise ServiceError(422, exc.code, exc.message) from exc

        started_at = run_in.started_at.astimezone(UTC) if run_in.started_at else now_utc
        finished_at = run_in.finished_at.astimezone(UTC) if run_in.finished_at else now_utc
        if finished_at < started_at:
            raise ServiceError(
                422,
                "invalid_run_timestamps",
                "finished_at must be on or after started_at",
            )

        if finished_at > now_utc + timedelta(minutes=5):
            raise ServiceError(422, "invalid_run_timestamps", "Run completion is in the future")
        # An empty scan is not evidence that the upstream returned HTTP 304.
        http_304_hits = run_in.http_304_hits
        checkpoint_payload = dict(run_in.checkpoint) if run_in.checkpoint is not None else None
        clean_err = run_in.error_code.strip() if run_in.error_code else None
        run_row = SchedulerRunLogModel(
            id=uuid.uuid4(),
            source_id=source.id,
            idempotency_key=idempotency_key,
            request_sha256=request_sha256,
            status=run_in.status,
            http_304_hits=http_304_hits,
            fetched_count=run_in.fetched_count,
            new_events_count=run_in.new_events_count,
            updated_events_count=run_in.updated_events_count,
            unchanged_count=run_in.unchanged_count,
            duration_ms=run_in.duration_ms,
            error_code=clean_err,
            checkpoint=checkpoint_payload,
            started_at=started_at,
            finished_at=finished_at,
        )
        self.session.add(run_row)

        # Different run keys can arrive concurrently on a source's first tick.
        source_lock = compute_advisory_lock_key(f"paddock:run-source:{source.id}")
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": source_lock})
        sched_state = (
            await self.session.execute(
                select(SourceScheduleStateModel)
                .where(SourceScheduleStateModel.source_id == source.id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if sched_state is None:
            base_interval = max(120, min(21600, (source.poll_interval_minutes or 60) * 60))
            sched_state = SourceScheduleStateModel(
                source_id=source.id,
                next_run_at=finished_at + timedelta(seconds=base_interval),
                poll_interval_seconds=base_interval,
                adaptive_min_seconds=120,
                adaptive_max_seconds=21600,
                priority=max(10, min(100, 100 - (source.tier - 1) * 15)),
                checkpoint={},
            )
            self.session.add(sched_state)
            await self.session.flush()

        # Keep late reports for audit without rewinding the latest checkpoint.
        if sched_state.last_run_at is not None and finished_at < sched_state.last_run_at:
            await self.session.commit()
            return self._run_model_to_receipt(run_row)
        sched_state.next_run_at = finished_at + timedelta(seconds=sched_state.poll_interval_seconds)
        sched_state.last_run_at = finished_at
        sched_state.updated_at = now_utc
        if run_in.duration_ms > 0:
            sched_state.last_latency_ms = run_in.duration_ms
            sched_state.avg_latency_ms = (
                float(run_in.duration_ms)
                if sched_state.avg_latency_ms is None
                else round(sched_state.avg_latency_ms * 0.7 + run_in.duration_ms * 0.3, 2)
            )
        merged_cp = dict(sched_state.checkpoint or {})
        if checkpoint_payload is not None:
            # External producers never configure HTTP fetch targets or validators.
            reserved = {"target_url", "etag", "last_modified", "content_sha256"}
            merged_cp.update({k: v for k, v in checkpoint_payload.items() if k not in reserved})
        merged_cp["last_status"] = run_in.status
        sched_state.checkpoint = merged_cp

        effective_failed = run_in.status == "failed" or clean_err is not None
        if effective_failed:
            sched_state.consecutive_failures += 1
            sched_state.last_error_code = clean_err or "producer_run_failed"
            sched_state.health_status = (
                "circuit_open"
                if sched_state.consecutive_failures >= 5
                else ("backoff" if sched_state.consecutive_failures >= 2 else "degraded")
            )
        elif run_in.status != "skipped":
            sched_state.consecutive_failures = 0
            sched_state.last_error_code = None
            sched_state.health_status = "healthy"
            sched_state.last_success_at = finished_at
            sched_state.items_discovered_total += run_in.new_events_count
            if run_in.status == "not_modified" or (
                run_in.new_events_count == 0 and run_in.updated_events_count == 0
            ):
                sched_state.consecutive_unchanged += 1
            else:
                sched_state.consecutive_unchanged = 0

        await self.session.commit()
        logger.info(
            "producer_run_recorded",
            run_id=str(run_row.id),
            source_id=source.id,
            status=run_row.status,
            new_events=run_row.new_events_count,
        )
        return self._run_model_to_receipt(run_row)

    async def get_producer_run_receipt(
        self,
        *,
        producer: AuthenticatedProducer,
        run_id: uuid.UUID,
    ) -> ProducerRunReceipt:
        """Return a producer run receipt strictly scoped to the caller's enabled source(s)."""
        run_row = (
            await self.session.execute(
                select(SchedulerRunLogModel).where(SchedulerRunLogModel.id == run_id)
            )
        ).scalar_one_or_none()
        if run_row is None or not producer.can_read_source(
            run_row.source_id, required_scope="receipts:read"
        ):
            raise ServiceError(
                404,
                "producer_run_not_found",
                f"Producer run '{run_id}' not found in caller scope",
            )
        await self.session.commit()
        return self._run_model_to_receipt(run_row)

    @staticmethod
    def _run_model_to_receipt(run_row: SchedulerRunLogModel) -> ProducerRunReceipt:
        recorded_dt = run_row.finished_at or run_row.started_at
        return ProducerRunReceipt(
            run_id=run_row.id,
            source_id=run_row.source_id,
            status=cast(
                Literal["success", "not_modified", "failed", "skipped"],
                run_row.status,
            ),
            fetched_count=run_row.fetched_count,
            new_events_count=run_row.new_events_count,
            updated_events_count=run_row.updated_events_count,
            unchanged_count=run_row.unchanged_count,
            duration_ms=run_row.duration_ms,
            error_code=run_row.error_code,
            checkpoint=dict(run_row.checkpoint or {}),
            recorded_at=format_rfc3339(recorded_dt),
        )

    async def submit_observation(
        self,
        *,
        producer: AuthenticatedProducer,
        idempotency_key: str,
        raw_payload: Mapping[str, Any],
        obs_in: ObservationIn,
        editorial_approval: bool = False,
        server_verified_official_url: bool = False,
    ) -> ReceiptWire:
        """Validate, idempotency-fence, and atomically resolve one source observation."""
        # 1. Source-scoped authorization check (403 if bound to different source or disabled)
        source = producer.authorize_write(obs_in.source_id)
        request_sha256 = compute_request_sha256(raw_payload)

        # 2. Acquire transaction-scoped advisory lock on (source_id, idempotency_key)
        idem_lock = compute_advisory_lock_key(f"paddock:idem:{source.id}:{idempotency_key}")
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": idem_lock})

        # 3. Check idempotent replay or conflicting key reuse BEFORE domain side effects
        existing_obs = (
            await self.session.execute(
                select(ObservationModel).where(
                    and_(
                        ObservationModel.source_id == source.id,
                        ObservationModel.idempotency_key == idempotency_key,
                    )
                )
            )
        ).scalar_one_or_none()

        if existing_obs is not None:
            if existing_obs.request_sha256 != request_sha256:
                raise ServiceError(
                    409,
                    "idempotency_conflict",
                    f"Idempotency-Key '{idempotency_key}' already used with a different payload",
                )
            review_id: uuid.UUID | None = None
            if existing_obs.state == ResolutionState.NEEDS_REVIEW.value:
                review_id = (
                    await self.session.execute(
                        select(ResolutionReviewTaskModel.id).where(
                            ResolutionReviewTaskModel.observation_id == existing_obs.id
                        )
                    )
                ).scalar_one_or_none()
            return ReceiptWire(
                observation_id=existing_obs.id,
                state=ResolutionState(existing_obs.state),
                event_id=existing_obs.event_id,
                review_task_id=review_id,
            )

        # 4. Strict domain & source policy validation (422 on violation)
        try:
            if not SOURCE_ID_RE.fullmatch(obs_in.source_id):
                raise PaddockDomainError("Invalid source_id pattern", code="invalid_source_id")
            if not obs_in.external_key.strip() or len(obs_in.external_key) > 256:
                raise PaddockDomainError(
                    "external_key must be 1..256 non-blank characters",
                    code="invalid_external_key",
                )
            validate_https_url(
                obs_in.source_url,
                allowed_hosts=source.allowed_hosts,
                field_name="source_url",
            )
            canonical_source_url = validate_social_source_url(obs_in.source_id, obs_in.source_url)
            require_aware_datetime(obs_in.observed_at, "observed_at")
            # This timestamp orders evidence within an alias. A bad producer
            # clock must not freeze all subsequent updates until a future date.
            if obs_in.observed_at > datetime.now(UTC) + timedelta(minutes=5):
                raise PaddockDomainError(
                    "Observation timestamp is in the future", code="invalid_observed_at"
                )
            if not SHA256_RE.fullmatch(obs_in.body_sha256):
                raise PaddockDomainError(
                    "body_sha256 must be a lowercase 64-hex SHA-256 digest",
                    code="invalid_body_sha256",
                )
            if obs_in.extractor_version is not None and not (
                1 <= len(obs_in.extractor_version.strip()) <= 40
            ):
                raise PaddockDomainError(
                    "extractor_version must be 1..40 non-blank characters",
                    code="invalid_extractor_version",
                )
            if obs_in.quality_score is not None and not (
                Decimal("0") <= obs_in.quality_score <= Decimal("1")
            ):
                raise PaddockDomainError(
                    "quality_score must be within [0, 1]", code="invalid_quality_score"
                )
            facts = _wire_to_facts(obs_in)
            ext_fields = validate_extended_fields(
                booking_status=obs_in.facts.booking_status,
                drivers=obs_in.facts.drivers,
                official_announcement_url=obs_in.facts.official_announcement_url,
                region=obs_in.facts.region,
                venue=obs_in.facts.venue,
                conflict_evidence=obs_in.facts.conflict_evidence,
            )
        except PaddockDomainError as exc:
            raise ServiceError(422, exc.code, exc.message) from exc

        # Validate parent_event_id if supplied (must exist and be a race_weekend)
        if facts.parent_event_id is not None:
            parent_rev = (
                await self.session.execute(
                    select(EventRevisionModel)
                    .join(
                        EventModel,
                        and_(
                            EventModel.id == EventRevisionModel.event_id,
                            EventModel.current_revision == EventRevisionModel.revision,
                        ),
                    )
                    .where(EventModel.id == facts.parent_event_id)
                )
            ).scalar_one_or_none()
            if parent_rev is None or parent_rev.kind != EventKind.RACE_WEEKEND.value:
                raise ServiceError(
                    422,
                    "invalid_parent_event",
                    "parent_event_id must reference an existing race_weekend event",
                )

        # A reschedule can change the city/year bucket while retaining its alias.
        alias_lock = compute_advisory_lock_key(
            f"paddock:alias:{source.id}:{obs_in.external_key.strip()}"
        )
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": alias_lock})

        # 5. Acquire candidate blocking lock so concurrent observations never duplicate events
        block_ns = compute_blocking_lock_namespace(facts)
        block_lock = compute_advisory_lock_key(block_ns)
        if block_lock != idem_lock:
            # Acquire advisory lock on blocking bucket while idem_lock is held
            await self.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": block_lock})

        # 6. Insert immutable Observation row (`pending` before disposition update)
        obs_id = uuid.uuid4()
        raw_facts_obj = dict(raw_payload.get("facts") or {})
        obs_row = ObservationModel(
            id=obs_id,
            source_id=source.id,
            external_key=obs_in.external_key.strip(),
            idempotency_key=idempotency_key,
            request_sha256=request_sha256,
            source_url=canonical_source_url,
            observed_at=obs_in.observed_at.astimezone(UTC),
            body_sha256=obs_in.body_sha256,
            facts=raw_facts_obj,
            flowtracer_snapshot_id=obs_in.flowtracer_snapshot_id,
            flowtracer_raw_item_id=obs_in.flowtracer_raw_item_id,
            extractor_version=obs_in.extractor_version,
            quality_score=obs_in.quality_score,
            state=ResolutionState.PENDING.value,
        )
        self.session.add(obs_row)
        await self.session.flush()

        # 7. Load candidate canonical events & evaluate Automated Trust Gate
        candidates = await self._load_candidate_records(source.id, obs_row.external_key, facts)
        corroborating_quarantined: list[
            tuple[ObservationModel, ResolutionReviewTaskModel, EventFacts, ExtendedRevisionFields]
        ] = []
        corroborated_by_official = False
        corroborated_by_existing = False
        needs_corroboration = is_social_feed(source.id) or is_discovery_gated_feed(source.id)
        if needs_corroboration and not editorial_approval:
            corroborated_by_official = any(
                not is_social_feed(c.primary_source_id)
                and not is_discovery_gated_feed(c.primary_source_id)
                and check_corroboration_match(facts, c.facts)
                for c in candidates
            )
            if not corroborated_by_official:
                # 3rd-source recognition: an incoming social/discovery observation matching an
                # already-published corroborated event from a distinct source attaches cleanly.
                corroborated_by_existing = any(
                    c.primary_source_id != source.id
                    and not any(alias_src == source.id for alias_src, _ in c.aliases)
                    and check_corroboration_match(facts, c.facts)
                    for c in candidates
                )
            if not corroborated_by_official and not corroborated_by_existing:
                corroborating_quarantined = await self._find_corroborating_quarantined(
                    exclude_source_id=source.id,
                    incoming_facts=facts,
                )

        # NEVER trust client-supplied official_url_verified=True from an unreviewed producer token!
        effective_official_url_verified = bool(
            server_verified_official_url
            or (
                obs_in.facts.official_url_verified
                and (editorial_approval or producer.has_admin_write_scope())
            )
        )
        trust = evaluate_automated_trust_gate(
            source_id=source.id,
            source_url=canonical_source_url,
            official_announcement_url=ext_fields.official_announcement_url,
            official_url_verified=effective_official_url_verified,
            editorial_approval=editorial_approval,
            corroborating_source_count=len({o.source_id for o, _, _, _ in corroborating_quarantined}),
            corroborated_by_official=corroborated_by_official,
            corroborated_by_existing=corroborated_by_existing,
        )
        # The alias lock serializes competing ledgers. Equal timestamps carry
        # no ordering information, even if both Muse payloads passed review.
        same_time_conflict = False
        if (source.id in REVIEWED_FEEDS or source.id in DISCOVERY_GATED_FEEDS) and trust.trusted:
            conflicting = select(ObservationModel.id).where(
                ObservationModel.source_id == source.id,
                ObservationModel.external_key == obs_row.external_key,
                ObservationModel.state == ResolutionState.APPLIED.value,
                ObservationModel.observed_at == obs_row.observed_at,
                ObservationModel.request_sha256 != request_sha256,
            )
            same_time_conflict = bool(await self.session.scalar(select(conflicting.exists())))
        decision = resolve_observation(
            same_time_conflict=same_time_conflict,
            source_id=source.id,
            source_tier=AuthorityTier(source.tier),
            external_key=obs_row.external_key,
            observed_at=obs_row.observed_at,
            facts=facts,
            existing_events=candidates,
            authoritative_first_party=trust.trusted,
        )
        decision = enforce_gated_create_guard(
            source_id=source.id,
            decision=decision,
            editorial_approval=editorial_approval,
            effective_official_url_verified=effective_official_url_verified,
            has_corroborating_quarantined=bool(corroborating_quarantined),
            trust_reason=trust.reason,
        )
        now_utc = datetime.now(UTC)

        if decision.state is ResolutionState.NEEDS_REVIEW:
            obs_row.state = ResolutionState.NEEDS_REVIEW.value
            obs_row.event_id = None
            obs_row.decided_by = "resolver-v2"
            obs_row.decided_at = now_utc
            obs_row.decision_note = decision.reason
            conflict_code = decision.conflict_code or "manual_review_required"
            if (
                conflict_code == "unverified_secondary_source"
                and is_discovery_gated_feed(source.id)
            ):
                conflict_code = "unverified_discovery_source"
            review_task = ResolutionReviewTaskModel(
                id=uuid.uuid4(),
                observation_id=obs_row.id,
                candidate_event_ids=list(decision.candidate_event_ids),
                conflict_code=conflict_code,
                status="open",
            )
            self.session.add(review_task)
            await self.session.commit()
            logger.info(
                "observation_queued_for_review",
                observation_id=str(obs_row.id),
                source_id=source.id,
                conflict_code=review_task.conflict_code,
            )
            return ReceiptWire(
                observation_id=obs_row.id,
                state=ResolutionState.NEEDS_REVIEW,
                event_id=None,
                review_task_id=review_task.id,
            )

        # Applied disposition: create new event OR update/attach to matched event under row lock
        assert decision.merged_facts is not None
        merged = decision.merged_facts

        if decision.action == "create_event":
            # If promoted via multi-source corroboration, merge confirmed facts AND extended fields
            # from corroborated quarantined observations (newer non-null wins, preserving prior non-null).
            merged_ext = ext_fields
            for _, _, q_facts, q_ext in corroborating_quarantined:
                merged = merge_event_facts(
                    existing=q_facts,
                    existing_tier=AuthorityTier(source.tier),
                    incoming=merged,
                    incoming_tier=AuthorityTier(source.tier),
                    same_alias=True,
                    existing_source_id=source.id,
                    incoming_source_id=source.id,
                )
                merged_ext = merge_corroborated_extended_fields(
                    existing=q_ext,
                    incoming=merged_ext,
                )

            new_event_id = uuid.uuid4()
            event_row = EventModel(
                id=new_event_id,
                parent_event_id=merged.parent_event_id,
                current_revision=1,
            )
            self.session.add(event_row)
            await self.session.flush()

            obs_row.state = ResolutionState.APPLIED.value
            obs_row.event_id = new_event_id
            obs_row.decided_by = "auto-trust-gate-v2" if corroborating_quarantined else "resolver-v2"
            obs_row.decided_at = now_utc
            obs_row.decision_note = (
                f"{decision.reason} ({trust.reason})"
                if trust.reason != "official_first_party_feed"
                else decision.reason
            )
            await self.session.flush()

            self.session.add(
                EventAliasModel(
                    source_id=source.id,
                    external_key=obs_row.external_key,
                    event_id=new_event_id,
                    first_observation_id=obs_row.id,
                )
            )
            rev_row = self._build_revision_model(
                event_id=new_event_id,
                revision=1,
                facts=merged,
                ext=merged_ext,
                primary_observation_id=obs_row.id,
                published_at=now_utc,
                decided_by=obs_row.decided_by,
                reason=obs_row.decision_note,
            )
            self.session.add(rev_row)
            await self.session.flush()

            self.session.add(
                SupportingObservationModel(
                    event_id=new_event_id,
                    revision=1,
                    observation_id=obs_row.id,
                )
            )
            # Auto-promote any corroborated quarantined observations and close their open review tasks
            for q_obs, q_task, _, _ in corroborating_quarantined:
                q_obs.state = ResolutionState.APPLIED.value
                q_obs.event_id = new_event_id
                q_obs.decided_by = "auto-trust-gate-v2"
                q_obs.decided_at = now_utc
                q_obs.decision_note = (
                    f"auto-promoted via independent corroboration from {source.id}"
                )
                q_task.status = "resolved_created"
                q_task.resolved_event_id = new_event_id
                q_task.resolved_by = "auto-trust-gate-v2"
                q_task.resolved_at = now_utc
                q_task.resolution_note = (
                    f"corroborated by distinct trusted source {source.id}"
                )
                await self.session.flush()
                existing_q_alias = (
                    await self.session.execute(
                        select(EventAliasModel).where(
                            and_(
                                EventAliasModel.source_id == q_obs.source_id,
                                EventAliasModel.external_key == q_obs.external_key,
                            )
                        )
                    )
                ).scalar_one_or_none()
                if existing_q_alias is None:
                    self.session.add(
                        EventAliasModel(
                            source_id=q_obs.source_id,
                            external_key=q_obs.external_key,
                            event_id=new_event_id,
                            first_observation_id=q_obs.id,
                        )
                    )
                self.session.add(
                    SupportingObservationModel(
                        event_id=new_event_id,
                        revision=1,
                        observation_id=q_obs.id,
                    )
                )
            for notif in build_notifications_for_revision(
                event_id=new_event_id,
                revision=1,
                new_rev=rev_row,
                prev_rev=None,
                created_at=now_utc,
                source_id=source.id,
            ):
                self.session.add(notif)
            await self.session.commit()
            logger.info(
                "observation_created_event",
                observation_id=str(obs_row.id),
                event_id=str(new_event_id),
                source_id=source.id,
                trust_reason=trust.reason,
                corroborated_count=len(corroborating_quarantined),
            )
            return ReceiptWire(
                observation_id=obs_row.id,
                state=ResolutionState.APPLIED,
                event_id=new_event_id,
                review_task_id=None,
            )

        # Matched existing event -> lock row with SELECT ... FOR UPDATE
        assert decision.matched_event_id is not None
        locked_event = (
            await self.session.execute(
                select(EventModel)
                .where(EventModel.id == decision.matched_event_id)
                .with_for_update()
            )
        ).scalar_one()

        # Booking fields are not in EventFacts. A delayed snapshot can look like
        # a core no-op while reopening a sold-out event. Check the alias's full
        # applied history, including newer evidence that did not bump a revision.
        newer = select(ObservationModel.id).where(
            ObservationModel.source_id == source.id,
            ObservationModel.external_key == obs_row.external_key,
            ObservationModel.state == ResolutionState.APPLIED.value,
            ObservationModel.observed_at > obs_row.observed_at,
            ObservationModel.event_id == locked_event.id,
        )
        late = bool(await self.session.scalar(select(newer.exists())))
        obs_row.state = ResolutionState.APPLIED.value
        obs_row.event_id = locked_event.id
        obs_row.decided_by = "resolver-v1.1"
        obs_row.decided_at = now_utc
        obs_row.decision_note = "older evidence without revision" if late else decision.reason
        await self.session.flush()

        if decision.link_new_alias:
            existing_alias = (
                await self.session.execute(
                    select(EventAliasModel).where(
                        and_(
                            EventAliasModel.source_id == source.id,
                            EventAliasModel.external_key == obs_row.external_key,
                        )
                    )
                )
            ).scalar_one_or_none()
            if existing_alias is None:
                self.session.add(
                    EventAliasModel(
                        source_id=source.id,
                        external_key=obs_row.external_key,
                        event_id=locked_event.id,
                        first_observation_id=obs_row.id,
                    )
                )

        current_rev_row = (
            await self.session.execute(
                select(EventRevisionModel).where(
                    and_(
                        EventRevisionModel.event_id == locked_event.id,
                        EventRevisionModel.revision == locked_event.current_revision,
                    )
                )
            )
        ).scalar_one()
        primary_obs_row = (
            await self.session.execute(
                select(ObservationModel).where(
                    ObservationModel.id == current_rev_row.primary_observation_id
                )
            )
        ).scalar_one()
        primary_src = (
            await self.session.execute(
                select(SourceModel).where(SourceModel.id == primary_obs_row.source_id)
            )
        ).scalar_one()

        in_rank = effective_authority_rank(
            AuthorityTier(source.tier),
            merged.kind,
            merged.activity_category,
            source_id=source.id,
        )
        ex_rank = effective_authority_rank(
            AuthorityTier(primary_src.tier),
            merged.kind,
            merged.activity_category,
            source_id=primary_src.id,
        )
        same_alias_source = source.id == primary_src.id
        merged_ext = merge_extended_fields(
            existing=current_rev_row,
            incoming=ext_fields,
            incoming_wins=same_alias_source or (in_rank <= ex_rank),
        )
        ext_changed = (
            decision.action != "attach_supporting_only"
            and extended_fields_changed(current_rev_row, merged_ext)
        )

        if late or (
            decision.action
            in (
                "noop_unchanged",
                "attach_supporting_only",
                "merge_alias_attach_only",
            )
            and not ext_changed
        ):
            self.session.add(
                SupportingObservationModel(
                    event_id=locked_event.id,
                    revision=locked_event.current_revision,
                    observation_id=obs_row.id,
                )
            )
            await self.session.commit()
            logger.info(
                "observation_attached_without_revision_bump",
                observation_id=str(obs_row.id),
                event_id=str(locked_event.id),
                revision=locked_event.current_revision,
                action=decision.action,
            )
            return ReceiptWire(
                observation_id=obs_row.id,
                state=ResolutionState.APPLIED,
                event_id=locked_event.id,
                review_task_id=None,
            )

        # Publish revision N + 1 while preserving history and carrying forward supporting obs
        next_rev = locked_event.current_revision + 1
        prev_supporting_ids = list(
            (
                await self.session.execute(
                    select(SupportingObservationModel.observation_id).where(
                        and_(
                            SupportingObservationModel.event_id == locked_event.id,
                            SupportingObservationModel.revision == locked_event.current_revision,
                        )
                    )
                )
            )
            .scalars()
            .all()
        )

        chosen_primary_obs_id = (
            obs_row.id if in_rank <= ex_rank else current_rev_row.primary_observation_id
        )
        rev_reason = (
            decision.reason
            if not ext_changed
            or decision.action in ("publish_revision", "merge_alias_publish_revision")
            else f"published revision {next_rev} (extended metadata / booking_status update)"
        )

        new_rev_row = self._build_revision_model(
            event_id=locked_event.id,
            revision=next_rev,
            facts=merged,
            ext=merged_ext,
            primary_observation_id=chosen_primary_obs_id,
            published_at=now_utc,
            decided_by="resolver-v1.1",
            reason=rev_reason,
        )
        self.session.add(new_rev_row)
        await self.session.flush()

        all_supporting = set(prev_supporting_ids) | {obs_row.id}
        for sup_obs_id in all_supporting:
            self.session.add(
                SupportingObservationModel(
                    event_id=locked_event.id,
                    revision=next_rev,
                    observation_id=sup_obs_id,
                )
            )

        for notif in build_notifications_for_revision(
            event_id=locked_event.id,
            revision=next_rev,
            new_rev=new_rev_row,
            prev_rev=current_rev_row,
            created_at=now_utc,
            source_id=source.id,
        ):
            self.session.add(notif)

        locked_event.current_revision = next_rev
        locked_event.parent_event_id = merged.parent_event_id
        await self.session.commit()
        logger.info(
            "observation_published_revision",
            observation_id=str(obs_row.id),
            event_id=str(locked_event.id),
            revision=next_rev,
            action=decision.action,
        )
        return ReceiptWire(
            observation_id=obs_row.id,
            state=ResolutionState.APPLIED,
            event_id=locked_event.id,
            review_task_id=None,
        )

    async def record_source_fetch_failure(
        self,
        *,
        source_id: str,
        signal_code: str,
        source_url: str | None = None,
        http_status: int | None = None,
        detail: str | None = None,
    ) -> FetchFailureIsolationReport:
        """Record upstream fetch failure while proving published events are never mutated."""
        src = (
            await self.session.execute(select(SourceModel).where(SourceModel.id == source_id))
        ).scalar_one_or_none()
        if src is None:
            raise ServiceError(404, "source_not_found", f"Source '{source_id}' is not registered")

        # Evaluate lifecycle isolation guard across all events linked to this source
        linked_revs = list(
            (
                await self.session.execute(
                    select(EventRevisionModel)
                    .join(
                        EventModel,
                        and_(
                            EventModel.id == EventRevisionModel.event_id,
                            EventModel.current_revision == EventRevisionModel.revision,
                        ),
                    )
                    .join(EventAliasModel, EventAliasModel.event_id == EventModel.id)
                    .where(EventAliasModel.source_id == source_id)
                )
            )
            .scalars()
            .all()
        )
        normalized_code = signal_code.strip().casefold() or "upstream_fetch_failure"
        for rev in linked_revs:
            decision = evaluate_upstream_failure(normalized_code, EventLifecycle(rev.lifecycle))
            assert not decision.allowed
            assert decision.next_lifecycle == EventLifecycle(rev.lifecycle)
            normalized_code = decision.conflict_code or normalized_code

        failure_row = SourceFetchFailureModel(
            id=uuid.uuid4(),
            source_id=source_id,
            signal_code=normalized_code,
            source_url=source_url,
            http_status=http_status,
            detail=detail,
        )
        self.session.add(failure_row)
        await self.session.commit()
        logger.warning(
            "source_fetch_failure_isolated",
            source_id=source_id,
            signal_code=normalized_code,
            http_status=http_status,
            published_events_preserved=len(linked_revs),
        )
        return FetchFailureIsolationReport(
            failure_id=failure_row.id,
            source_id=source_id,
            signal_code=normalized_code,
            published_events_checked=len(linked_revs),
            events_mutated=0,
            revisions_created=0,
        )

    async def _load_candidate_records(
        self,
        source_id: str,
        external_key: str,
        incoming_facts: EventFacts,
    ) -> list[CandidateEventRecord]:
        """Load exact alias match + active canonical revisions for blocking."""
        alias_hit_event_id = (
            await self.session.execute(
                select(EventAliasModel.event_id).where(
                    and_(
                        EventAliasModel.source_id == source_id,
                        EventAliasModel.external_key == external_key,
                    )
                )
            )
        ).scalar_one_or_none()

        stmt = (
            select(EventRevisionModel, ObservationModel, SourceModel)
            .join(
                EventModel,
                and_(
                    EventModel.id == EventRevisionModel.event_id,
                    EventModel.current_revision == EventRevisionModel.revision,
                ),
            )
            .join(
                ObservationModel,
                ObservationModel.id == EventRevisionModel.primary_observation_id,
            )
            .join(
                SourceModel,
                SourceModel.id == ObservationModel.source_id,
            )
            .where(EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY)
        )

        if alias_hit_event_id is not None:
            stmt = stmt.where(EventRevisionModel.event_id == alias_hit_event_id)
        elif incoming_facts.kind is EventKind.RACE_WEEKEND:
            stmt = stmt.where(EventRevisionModel.kind == EventKind.RACE_WEEKEND.value)
        else:
            stmt = stmt.where(EventRevisionModel.kind != EventKind.RACE_WEEKEND.value)

        if alias_hit_event_id is None:
            # Mirror the resolver's three-day shortlist. Keep undated candidates
            # for edition matching. An exact alias may move arbitrarily far.
            first = incoming_facts.start_date
            if first is not None:
                last = incoming_facts.end_date or first
                earliest = date.fromordinal(max(1, first.toordinal() - 3))
                latest = date.fromordinal(min(date.max.toordinal(), last.toordinal() + 3))
                stmt = stmt.where(or_(
                    EventRevisionModel.start_date.is_(None),
                    and_(
                        EventRevisionModel.start_date <= latest,
                        func.coalesce(EventRevisionModel.end_date, EventRevisionModel.start_date)
                        >= earliest,
                    ),
                ))

        rows = (await self.session.execute(stmt)).all()
        if not rows:
            return []

        event_ids = [rev.event_id for rev, _, _ in rows]
        alias_rows = (
            (
                await self.session.execute(
                    select(EventAliasModel).where(EventAliasModel.event_id.in_(event_ids))
                )
            )
            .scalars()
            .all()
        )
        aliases_by_event: dict[uuid.UUID, list[tuple[str, str]]] = {eid: [] for eid in event_ids}
        for a in alias_rows:
            aliases_by_event[a.event_id].append((a.source_id, a.external_key))

        records: list[CandidateEventRecord] = []
        for rev, primary_obs, primary_src in rows:
            records.append(
                CandidateEventRecord(
                    event_id=rev.event_id,
                    revision=rev.revision,
                    facts=_model_to_facts(rev),
                    primary_source_id=primary_src.id,
                    primary_tier=AuthorityTier(primary_src.tier),
                    primary_observed_at=primary_obs.observed_at,
                    aliases=tuple(aliases_by_event.get(rev.event_id, [])),
                )
            )
        return records

    @staticmethod
    def _build_revision_model(
        *,
        event_id: uuid.UUID,
        revision: int,
        facts: EventFacts,
        ext: ExtendedRevisionFields,
        primary_observation_id: uuid.UUID,
        published_at: datetime,
        decided_by: str,
        reason: str,
    ) -> EventRevisionModel:
        return EventRevisionModel(
            event_id=event_id,
            revision=revision,
            kind=facts.kind.value,
            activity_category=facts.activity_category.value,
            lifecycle=facts.lifecycle.value,
            booking_status=ext.booking_status.value,
            parent_event_id=facts.parent_event_id,
            title=facts.title,
            organizer=facts.organizer,
            location=facts.location,
            region=ext.region,
            venue=ext.venue,
            start_date=facts.start_date,
            end_date=facts.end_date,
            starts_at=facts.starts_at,
            ends_at=facts.ends_at,
            time_zone=facts.time_zone,
            booking_at=facts.booking_at,
            booking_channel=facts.booking_channel,
            booking_url=facts.booking_url,
            team=facts.team.value if facts.team else None,
            drivers=list(ext.drivers),
            official_announcement_url=ext.official_announcement_url,
            conflict_evidence=list(ext.conflict_evidence),
            summary=facts.summary,
            cover_title=facts.cover_title,
            edition=facts.edition,
            accent_hex=facts.accent_hex,
            poster_url=facts.poster_url,
            announced_at=facts.announced_at,
            latitude=facts.coordinates.latitude if facts.coordinates else None,
            longitude=facts.coordinates.longitude if facts.coordinates else None,
            price_min=facts.pricing.amount_min if facts.pricing else None,
            price_max=facts.pricing.amount_max if facts.pricing else None,
            currency=facts.pricing.currency if facts.pricing else None,
            price_label=facts.pricing.display_label if facts.pricing else None,
            primary_observation_id=primary_observation_id,
            published_at=published_at,
            decided_by=decided_by,
            reason=reason,
        )

    async def _find_corroborating_quarantined(
        self,
        *,
        exclude_source_id: str,
        incoming_facts: EventFacts,
    ) -> list[tuple[ObservationModel, ResolutionReviewTaskModel, EventFacts, ExtendedRevisionFields]]:
        """Find open quarantined social/discovery observations from distinct sources corroborating `incoming_facts`."""
        stmt = (
            select(ObservationModel, ResolutionReviewTaskModel)
            .join(
                ResolutionReviewTaskModel,
                ResolutionReviewTaskModel.observation_id == ObservationModel.id,
            )
            .where(
                and_(
                    ObservationModel.state == ResolutionState.NEEDS_REVIEW.value,
                    ObservationModel.source_id != exclude_source_id,
                    ResolutionReviewTaskModel.status == "open",
                    ResolutionReviewTaskModel.conflict_code.in_(
                        ("unverified_secondary_source", "unverified_discovery_source")
                    ),
                )
            )
            .order_by(ObservationModel.observed_at.desc())
            .limit(100)
        )
        rows = (await self.session.execute(stmt)).all()
        matched: list[
            tuple[ObservationModel, ResolutionReviewTaskModel, EventFacts, ExtendedRevisionFields]
        ] = []
        for q_obs, q_task in rows:
            try:
                parsed = ObservationIn.model_validate(
                    {
                        "source_id": q_obs.source_id,
                        "external_key": q_obs.external_key,
                        "source_url": q_obs.source_url,
                        "observed_at": q_obs.observed_at,
                        "body_sha256": q_obs.body_sha256,
                        "facts": q_obs.facts,
                    }
                )
                q_facts = _wire_to_facts(parsed)
                q_ext = validate_extended_fields(
                    booking_status=parsed.facts.booking_status,
                    drivers=parsed.facts.drivers,
                    official_announcement_url=parsed.facts.official_announcement_url,
                    region=parsed.facts.region,
                    venue=parsed.facts.venue,
                    conflict_evidence=parsed.facts.conflict_evidence,
                )
            except Exception:
                continue
            if check_corroboration_match(incoming_facts, q_facts):
                matched.append((q_obs, q_task, q_facts, q_ext))
        return matched

    async def list_review_tasks(
        self,
        *,
        status: Literal[
            "open", "resolved_linked", "resolved_created", "resolved_rejected", "all"
        ] = "open",
        limit: int = 50,
    ) -> ReviewTaskListWire:
        """List review tasks joined with their source observation payload."""
        stmt = (
            select(ResolutionReviewTaskModel, ObservationModel)
            .join(ObservationModel, ObservationModel.id == ResolutionReviewTaskModel.observation_id)
            .order_by(ResolutionReviewTaskModel.created_at.desc(), ResolutionReviewTaskModel.id.asc())
        )
        if status != "all":
            stmt = stmt.where(ResolutionReviewTaskModel.status == status)
        stmt = stmt.limit(limit)
        rows = (await self.session.execute(stmt)).all()
        items = [self._review_models_to_wire(task, obs) for task, obs in rows]
        return ReviewTaskListWire(items=items, total=len(items))

    async def resolve_review_task(
        self,
        *,
        task_id: uuid.UUID,
        body: ReviewResolveIn,
    ) -> ReviewTaskWire:
        """Resolve an open ResolutionReviewTaskModel with strict audit & domain validation."""
        resolved_by = body.resolved_by.strip()
        note = body.note.strip()
        if not resolved_by or not note:
            raise ServiceError(
                422,
                "invalid_review_resolution",
                "resolved_by and note must be non-blank",
            )

        row = (
            await self.session.execute(
                select(ResolutionReviewTaskModel, ObservationModel)
                .join(
                    ObservationModel,
                    ObservationModel.id == ResolutionReviewTaskModel.observation_id,
                )
                .where(ResolutionReviewTaskModel.id == task_id)
                .with_for_update()
            )
        ).first()
        if row is None:
            raise ServiceError(404, "review_task_not_found", f"Review task '{task_id}' not found")
        task, obs = row
        if task.status != "open":
            raise ServiceError(
                409,
                "review_already_resolved",
                f"Review task '{task_id}' is already resolved ({task.status})",
            )

        now_utc = datetime.now(UTC)

        if body.action == "reject":
            if body.target_event_id is not None or body.overrides:
                raise ServiceError(
                    422,
                    "invalid_review_resolution",
                    "reject action cannot specify target_event_id or overrides",
                )
            obs.state = ResolutionState.REJECTED.value
            obs.event_id = None
            obs.decided_by = resolved_by
            obs.decided_at = now_utc
            obs.decision_note = note
            task.status = "resolved_rejected"
            task.resolved_event_id = None
            task.resolved_by = resolved_by
            task.resolved_at = now_utc
            task.resolution_note = note
            await self.session.commit()
            return self._review_models_to_wire(task, obs)

        # Parse original observation facts & extended fields
        try:
            obs_in = ObservationIn.model_validate(
                {
                    "source_id": obs.source_id,
                    "external_key": obs.external_key,
                    "source_url": obs.source_url,
                    "observed_at": obs.observed_at,
                    "body_sha256": obs.body_sha256,
                    "facts": obs.facts,
                }
            )
            obs_facts = _wire_to_facts(obs_in)
            obs_ext = validate_extended_fields(
                booking_status=obs_in.facts.booking_status,
                drivers=obs_in.facts.drivers,
                official_announcement_url=obs_in.facts.official_announcement_url,
                region=obs_in.facts.region,
                venue=obs_in.facts.venue,
                conflict_evidence=obs_in.facts.conflict_evidence,
            )
        except (ValueError, PaddockDomainError) as exc:
            raise ServiceError(422, "invalid_observation", str(exc)) from exc

        if body.action == "approve_create":
            if body.target_event_id is not None:
                raise ServiceError(
                    422,
                    "invalid_review_resolution",
                    "approve_create cannot specify target_event_id",
                )
            final_facts, final_ext = _apply_review_overrides(obs_facts, obs_ext, body.overrides)
            new_event_id = uuid.uuid4()
            self.session.add(
                EventModel(
                    id=new_event_id,
                    parent_event_id=final_facts.parent_event_id,
                    current_revision=1,
                )
            )
            await self.session.flush()

            obs.state = ResolutionState.APPLIED.value
            obs.event_id = new_event_id
            obs.decided_by = resolved_by
            obs.decided_at = now_utc
            obs.decision_note = note
            await self.session.flush()

            existing_alias = (
                await self.session.execute(
                    select(EventAliasModel).where(
                        and_(
                            EventAliasModel.source_id == obs.source_id,
                            EventAliasModel.external_key == obs.external_key,
                        )
                    )
                )
            ).scalar_one_or_none()
            if existing_alias is None:
                self.session.add(
                    EventAliasModel(
                        source_id=obs.source_id,
                        external_key=obs.external_key,
                        event_id=new_event_id,
                        first_observation_id=obs.id,
                    )
                )

            rev_row = self._build_revision_model(
                event_id=new_event_id,
                revision=1,
                facts=final_facts,
                ext=final_ext,
                primary_observation_id=obs.id,
                published_at=now_utc,
                decided_by=resolved_by,
                reason=f"admin review approve_create: {note}",
            )
            self.session.add(rev_row)
            await self.session.flush()

            self.session.add(
                SupportingObservationModel(
                    event_id=new_event_id,
                    revision=1,
                    observation_id=obs.id,
                )
            )
            for notif in build_notifications_for_revision(
                event_id=new_event_id,
                revision=1,
                new_rev=rev_row,
                prev_rev=None,
                created_at=now_utc,
                source_id=obs.source_id,
            ):
                self.session.add(notif)

            task.status = "resolved_created"
            task.resolved_event_id = new_event_id
            task.resolved_by = resolved_by
            task.resolved_at = now_utc
            task.resolution_note = note
            await self.session.commit()
            return self._review_models_to_wire(task, obs)

        # approve_link or override -> requires target_event_id
        if body.target_event_id is None:
            raise ServiceError(
                422,
                "invalid_review_resolution",
                f"{body.action} requires target_event_id",
            )
        if body.action == "override" and not body.overrides:
            raise ServiceError(
                422,
                "invalid_review_resolution",
                "override action requires a non-empty overrides dictionary",
            )

        locked_event = (
            await self.session.execute(
                select(EventModel)
                .where(EventModel.id == body.target_event_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if locked_event is None:
            raise ServiceError(
                404,
                "event_not_found",
                f"Target event '{body.target_event_id}' not found",
            )

        current_rev_row = (
            await self.session.execute(
                select(EventRevisionModel).where(
                    and_(
                        EventRevisionModel.event_id == locked_event.id,
                        EventRevisionModel.revision == locked_event.current_revision,
                    )
                )
            )
        ).scalar_one()
        current_facts = _model_to_facts(current_rev_row)
        merged_base_ext = merge_extended_fields(
            existing=current_rev_row,
            incoming=obs_ext,
            incoming_wins=True,
        )
        # Apply incoming observation facts onto existing revision, then explicit overrides
        obs_src = (
            await self.session.execute(select(SourceModel).where(SourceModel.id == obs.source_id))
        ).scalar_one()
        merged_facts = merge_event_facts(
            existing=current_facts,
            existing_tier=AuthorityTier(obs_src.tier),
            incoming=obs_facts,
            incoming_tier=AuthorityTier(obs_src.tier),
            same_alias=True,
        )
        final_facts, final_ext = _apply_review_overrides(
            merged_facts, merged_base_ext, body.overrides
        )
        lc = evaluate_lifecycle_transition(
            current_facts.lifecycle,
            final_facts.lifecycle,
            has_replacement_schedule=(
                final_facts.start_date is not None or final_facts.starts_at is not None
            ),
            reviewer_override=body.allow_terminal_reversal,
        )
        if not lc.allowed:
            raise ServiceError(422, lc.conflict_code or "invalid_lifecycle", lc.reason)

        obs.state = ResolutionState.APPLIED.value
        obs.event_id = locked_event.id
        obs.decided_by = resolved_by
        obs.decided_at = now_utc
        obs.decision_note = note
        await self.session.flush()

        existing_alias = (
            await self.session.execute(
                select(EventAliasModel).where(
                    and_(
                        EventAliasModel.source_id == obs.source_id,
                        EventAliasModel.external_key == obs.external_key,
                    )
                )
            )
        ).scalar_one_or_none()
        if existing_alias is None:
            self.session.add(
                EventAliasModel(
                    source_id=obs.source_id,
                    external_key=obs.external_key,
                    event_id=locked_event.id,
                    first_observation_id=obs.id,
                )
            )

        next_rev = locked_event.current_revision + 1
        prev_supporting_ids = list(
            (
                await self.session.execute(
                    select(SupportingObservationModel.observation_id).where(
                        and_(
                            SupportingObservationModel.event_id == locked_event.id,
                            SupportingObservationModel.revision == locked_event.current_revision,
                        )
                    )
                )
            )
            .scalars()
            .all()
        )
        new_rev_row = self._build_revision_model(
            event_id=locked_event.id,
            revision=next_rev,
            facts=final_facts,
            ext=final_ext,
            primary_observation_id=obs.id,
            published_at=now_utc,
            decided_by=resolved_by,
            reason=f"admin review {body.action}: {note}",
        )
        self.session.add(new_rev_row)
        await self.session.flush()

        for sup_obs_id in set(prev_supporting_ids) | {obs.id}:
            self.session.add(
                SupportingObservationModel(
                    event_id=locked_event.id,
                    revision=next_rev,
                    observation_id=sup_obs_id,
                )
            )
        for notif in build_notifications_for_revision(
            event_id=locked_event.id,
            revision=next_rev,
            new_rev=new_rev_row,
            prev_rev=current_rev_row,
            created_at=now_utc,
            source_id=obs.source_id,
        ):
            self.session.add(notif)

        locked_event.current_revision = next_rev
        locked_event.parent_event_id = final_facts.parent_event_id
        task.status = "resolved_linked"
        task.resolved_event_id = locked_event.id
        task.resolved_by = resolved_by
        task.resolved_at = now_utc
        task.resolution_note = note
        await self.session.commit()
        return self._review_models_to_wire(task, obs)

    @staticmethod
    def _review_models_to_wire(
        task: ResolutionReviewTaskModel,
        obs: ObservationModel,
    ) -> ReviewTaskWire:
        return ReviewTaskWire(
            task_id=task.id,
            observation_id=obs.id,
            source_id=obs.source_id,
            external_key=obs.external_key,
            source_url=obs.source_url,
            observed_at=format_rfc3339(obs.observed_at),
            conflict_code=task.conflict_code,
            status=cast(
                Literal["open", "resolved_linked", "resolved_created", "resolved_rejected"],
                task.status,
            ),
            candidate_event_ids=list(task.candidate_event_ids or []),
            resolved_event_id=task.resolved_event_id,
            resolved_by=task.resolved_by,
            resolved_at=format_rfc3339(task.resolved_at) if task.resolved_at else None,
            resolution_note=task.resolution_note,
            facts=dict(obs.facts or {}),
            created_at=format_rfc3339(task.created_at),
        )

    async def bootstrap_default_sources(
        self,
        *,
        sources: Sequence[DefaultSourceSpec] = DEFAULT_BOOTSTRAP_SOURCES,
        update_existing_hosts: bool = True,
    ) -> BootstrapSourcesResult:
        """Idempotently register all 5 Muse Cloud sources + core official web/RSS sources."""
        created: list[str] = []
        updated: list[str] = []
        existing: list[str] = []
        enabled_sources: list[str] = []

        for spec in sources:
            row = (
                await self.session.execute(
                    select(SourceModel).where(SourceModel.id == spec.source_id)
                )
            ).scalar_one_or_none()
            if row is None:
                # Non-guessable random placeholder digest; issue real tokens via producer_token
                placeholder_digest = hash_producer_token(secrets.token_urlsafe(32))
                self.session.add(
                    SourceModel(
                        id=spec.source_id,
                        publisher=spec.publisher,
                        tier=spec.tier,
                        source_type=spec.source_type,
                        recommended_mode=spec.recommended_mode,
                        allowed_hosts=sorted(set(spec.allowed_hosts)),
                        poll_interval_minutes=spec.poll_interval_minutes,
                        authority_scope=spec.authority_scope,
                        token_sha256=placeholder_digest,
                        enabled=spec.enabled,
                    )
                )
                created.append(spec.source_id)
                if spec.enabled:
                    enabled_sources.append(spec.source_id)
            else:
                if update_existing_hosts:
                    existing_hosts = set(row.allowed_hosts or [])
                    merged_hosts = sorted(existing_hosts | set(spec.allowed_hosts))
                    if set(merged_hosts) != existing_hosts:
                        row.allowed_hosts = merged_hosts
                        updated.append(spec.source_id)
                    else:
                        existing.append(spec.source_id)
                else:
                    existing.append(spec.source_id)
                if row.enabled:
                    enabled_sources.append(spec.source_id)

        await self.session.commit()
        return BootstrapSourcesResult(
            created=tuple(created),
            updated=tuple(updated),
            existing=tuple(existing),
            enabled_sources=tuple(enabled_sources),
        )

    async def admin_bootstrap_default_sources(self) -> AdminBootstrapSourcesResponse:
        """Admin endpoint wrapper around idempotent `bootstrap_default_sources()`."""
        result = await self.bootstrap_default_sources()
        logger.info(
            "admin_sources_bootstrapped",
            created=len(result.created),
            updated=len(result.updated),
            unchanged=len(result.existing),
            total_defined=len(DEFAULT_BOOTSTRAP_SOURCES),
        )
        return AdminBootstrapSourcesResponse(
            created=list(result.created),
            updated=list(result.updated),
            unchanged=list(result.existing),
            total_defined=len(DEFAULT_BOOTSTRAP_SOURCES),
            enabled_sources=list(result.enabled_sources),
        )

    async def mint_producer_token(self, body: AdminMintTokenIn) -> AdminMintTokenResponse:
        """Mint a revocable SHA-256 producer token scoped to validated source IDs (zero DDL)."""
        clean_label = body.label.strip()
        if not clean_label:
            raise ServiceError(422, "invalid_label", "Token label must be non-blank")

        clean_scopes: list[str] = []
        seen_scopes: set[str] = set()
        for raw_scope in body.scopes:
            scope = raw_scope.strip()
            lowered = scope.lower()
            if (
                lowered.startswith("reviews:")
                or lowered.startswith("admin:")
                or lowered in {"admin", "*"}
                or lowered.startswith("source:")
            ):
                raise ServiceError(
                    422,
                    "privilege_escalation_forbidden",
                    f"Scope '{scope}' is forbidden on producer tokens",
                )
            if scope not in ALLOWED_MINT_PRODUCER_SCOPES:
                raise ServiceError(
                    422,
                    "invalid_scope",
                    f"Unsupported producer token scope '{scope}'",
                )
            if scope not in seen_scopes:
                seen_scopes.add(scope)
                clean_scopes.append(scope)

        unique_source_ids: list[str] = []
        seen_sources: set[str] = set()
        for raw_sid in body.allowed_source_ids:
            sid = raw_sid.strip()
            if not sid:
                raise ServiceError(422, "invalid_source_id", "allowed_source_ids cannot be blank")
            if sid not in seen_sources:
                seen_sources.add(sid)
                unique_source_ids.append(sid)

        existing_ids = set(
            (
                await self.session.execute(
                    select(SourceModel.id).where(SourceModel.id.in_(unique_source_ids))
                )
            )
            .scalars()
            .all()
        )
        missing = [sid for sid in unique_source_ids if sid not in existing_ids]
        if missing:
            raise ServiceError(
                404,
                "source_not_found",
                f"Unknown source_id(s): {', '.join(missing)}",
            )

        now_utc = datetime.now(UTC)
        expires_at = (
            now_utc + timedelta(days=body.expires_in_days)
            if body.expires_in_days is not None
            else None
        )
        token_id = uuid.uuid4()
        raw_token = secrets.token_urlsafe(32)
        digest = hash_producer_token(raw_token)

        stored_scopes = list(clean_scopes) + [f"source:{sid}" for sid in unique_source_ids[1:]]
        self.session.add(
            ProducerTokenModel(
                id=token_id,
                source_id=unique_source_ids[0],
                token_sha256=digest,
                label=clean_label,
                scopes=stored_scopes,
                expires_at=expires_at,
            )
        )
        await self.session.commit()
        logger.info(
            "admin_producer_token_minted",
            token_id=str(token_id),
            label=clean_label,
            allowed_source_ids=unique_source_ids,
            scopes=clean_scopes,
            expires_at=format_rfc3339(expires_at) if expires_at else None,
        )
        return AdminMintTokenResponse(
            token_id=token_id,
            label=clean_label,
            allowed_source_ids=unique_source_ids,
            scopes=clean_scopes,
            token=raw_token,
            expires_at=format_rfc3339(expires_at) if expires_at else None,
        )

    async def revoke_producer_token(self, token_id: uuid.UUID) -> AdminRevokeTokenResponse:
        """Immediately revoke a producer token by ID (idempotent)."""
        row = (
            await self.session.execute(
                select(ProducerTokenModel).where(ProducerTokenModel.id == token_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(404, "token_not_found", f"Producer token '{token_id}' not found")
        if row.revoked_at is None:
            row.revoked_at = datetime.now(UTC)
            row.revoked_reason = "admin_revoked"
            await self.session.commit()
            logger.info("admin_producer_token_revoked", token_id=str(token_id))
        return AdminRevokeTokenResponse(
            token_id=row.id,
            revoked_at=format_rfc3339(row.revoked_at),
        )

    async def withdraw_event(
        self,
        *,
        event_id: uuid.UUID,
        body: AdminWithdrawEventIn,
    ) -> AdminWithdrawEventResponse:
        """Non-destructively cancel or unpublish a published event (zero DDL, full audit trail)."""
        clean_reason = body.reason.strip()
        if not clean_reason:
            raise ServiceError(422, "invalid_reason", "Withdrawal reason must be non-blank")

        event_row = (
            await self.session.execute(
                select(EventModel).where(EventModel.id == event_id).with_for_update()
            )
        ).scalar_one_or_none()
        if event_row is None:
            raise ServiceError(404, "event_not_found", f"Event '{event_id}' not found")

        current_rev = (
            await self.session.execute(
                select(EventRevisionModel).where(
                    and_(
                        EventRevisionModel.event_id == event_id,
                        EventRevisionModel.revision == event_row.current_revision,
                    )
                )
            )
        ).scalar_one_or_none()
        if current_rev is None:
            raise ServiceError(404, "event_not_found", f"Event '{event_id}' current revision missing")

        target_decided_by = (
            ADMIN_WITHDRAW_DECIDED_BY if body.mode == "unpublish" else ADMIN_CANCEL_DECIDED_BY
        )
        already_applied = (
            (body.mode == "unpublish" and current_rev.decided_by == ADMIN_WITHDRAW_DECIDED_BY)
            or (
                body.mode == "cancel"
                and current_rev.lifecycle == EventLifecycle.CANCELLED.value
                and current_rev.booking_url is None
                and current_rev.decided_by in {ADMIN_CANCEL_DECIDED_BY, ADMIN_WITHDRAW_DECIDED_BY}
            )
        )
        if already_applied:
            return AdminWithdrawEventResponse(
                event_id=event_row.id,
                mode=body.mode,
                previous_revision=current_rev.revision,
                revision=current_rev.revision,
                lifecycle=EventLifecycle(current_rev.lifecycle),
                booking_status=BookingStatus(current_rev.booking_status),
                booking_url=current_rev.booking_url,
                withdrawn=current_rev.decided_by == ADMIN_WITHDRAW_DECIDED_BY,
                notification_type=NotificationType.EVENT_CANCELLED,
                reason=current_rev.reason,
                withdrawn_at=format_rfc3339(current_rev.published_at),
            )

        now_utc = datetime.now(UTC)
        prev_rev_num = event_row.current_revision
        next_rev_num = prev_rev_num + 1

        prev_supporting_ids = list(
            (
                await self.session.execute(
                    select(SupportingObservationModel.observation_id).where(
                        and_(
                            SupportingObservationModel.event_id == event_id,
                            SupportingObservationModel.revision == prev_rev_num,
                        )
                    )
                )
            )
            .scalars()
            .all()
        )

        new_rev_row = EventRevisionModel(
            event_id=event_id,
            revision=next_rev_num,
            kind=current_rev.kind,
            activity_category=current_rev.activity_category,
            lifecycle=EventLifecycle.CANCELLED.value,
            booking_status=BookingStatus.CLOSED.value,
            parent_event_id=current_rev.parent_event_id,
            title=current_rev.title,
            organizer=current_rev.organizer,
            location=current_rev.location,
            region=current_rev.region,
            venue=current_rev.venue,
            start_date=current_rev.start_date,
            end_date=current_rev.end_date,
            starts_at=current_rev.starts_at,
            ends_at=current_rev.ends_at,
            time_zone=current_rev.time_zone,
            booking_at=None,
            booking_channel=None,
            booking_url=None,
            team=current_rev.team,
            drivers=list(current_rev.drivers or []),
            official_announcement_url=current_rev.official_announcement_url,
            conflict_evidence=list(current_rev.conflict_evidence or []),
            summary=current_rev.summary,
            cover_title=current_rev.cover_title,
            edition=current_rev.edition,
            accent_hex=current_rev.accent_hex,
            poster_url=current_rev.poster_url,
            announced_at=current_rev.announced_at,
            latitude=current_rev.latitude,
            longitude=current_rev.longitude,
            price_min=current_rev.price_min,
            price_max=current_rev.price_max,
            currency=current_rev.currency,
            primary_observation_id=current_rev.primary_observation_id,
            published_at=now_utc,
            decided_by=target_decided_by,
            reason=f"admin_withdraw:{body.mode}: {clean_reason}",
        )
        self.session.add(new_rev_row)
        await self.session.flush()

        supporting_to_copy = set(prev_supporting_ids) | {current_rev.primary_observation_id}
        for sup_obs_id in supporting_to_copy:
            self.session.add(
                SupportingObservationModel(
                    event_id=event_id,
                    revision=next_rev_num,
                    observation_id=sup_obs_id,
                )
            )

        self.session.add(
            EventNotificationModel(
                notification_id=uuid.uuid4(),
                event_id=event_id,
                revision=next_rev_num,
                notification_type=NotificationType.EVENT_CANCELLED.value,
                previous_lifecycle=current_rev.lifecycle,
                new_lifecycle=EventLifecycle.CANCELLED.value,
                previous_booking_status=current_rev.booking_status,
                new_booking_status=BookingStatus.CLOSED.value,
                summary=f"Admin {body.mode}: {current_rev.title}",
                payload={
                    "mode": body.mode,
                    "withdrawn": body.mode == "unpublish",
                    "reason": clean_reason,
                    "decided_by": target_decided_by,
                },
                created_at=now_utc,
            )
        )

        event_row.current_revision = next_rev_num
        await self.session.commit()
        logger.info(
            "admin_event_withdrawn",
            event_id=str(event_id),
            mode=body.mode,
            previous_revision=prev_rev_num,
            revision=next_rev_num,
            reason=clean_reason,
        )
        return AdminWithdrawEventResponse(
            event_id=event_row.id,
            mode=body.mode,
            previous_revision=prev_rev_num,
            revision=next_rev_num,
            lifecycle=EventLifecycle.CANCELLED,
            booking_status=BookingStatus.CLOSED,
            booking_url=None,
            withdrawn=body.mode == "unpublish",
            notification_type=NotificationType.EVENT_CANCELLED,
            reason=new_rev_row.reason,
            withdrawn_at=format_rfc3339(now_utc),
        )
