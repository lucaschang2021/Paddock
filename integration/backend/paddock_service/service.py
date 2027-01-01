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
from typing import Any, Literal, cast

import structlog
from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from paddock_service import API_VERSION
from paddock_service.auth import AuthenticatedProducer
from paddock_service.intelligence import (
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
    ResolutionState,
    TeamLivery,
    booking_entry,
    compute_advisory_lock_key,
    compute_blocking_lock_namespace,
    compute_request_sha256,
    evaluate_upstream_failure,
    format_rfc3339,
    infer_activity_category,
    require_aware_datetime,
    resolve_observation,
    validate_https_url,
)
from paddock_service.ios_projection import project_ios_drop_event
from paddock_service.models import (
    EventAliasModel,
    EventModel,
    EventNotificationModel,
    EventRevisionModel,
    ObservationModel,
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
    validate_extended_fields,
)
from paddock_service.schemas import (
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


def encode_event_cursor(last_event_id: uuid.UUID) -> str:
    raw = json.dumps({"v": "1.1", "after": str(last_event_id)}, separators=(",", ":")).encode(
        "utf-8"
    )
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_event_cursor(cursor: str) -> uuid.UUID:
    if not cursor or len(cursor) > 512:
        raise ServiceError(400, "invalid_cursor", "Cursor must be 1..512 characters")
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(decoded, dict) or decoded.get("v") != "1.1":
            raise ValueError("bad version")
        return uuid.UUID(str(decoded["after"]))
    except (ValueError, KeyError, binascii.Error, UnicodeDecodeError) as exc:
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
        booking_url=booking_entry(
            rev.lifecycle, rev.booking_status, rev.booking_url, rev.official_announcement_url
        ),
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


ADMIN_WITHDRAW_DECIDED_BY = "admin-withdraw"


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
        after_uuid = decode_event_cursor(params.cursor) if params.cursor else None

        stmt = (
            select(EventRevisionModel)
            .join(
                EventModel,
                and_(
                    EventModel.id == EventRevisionModel.event_id,
                    EventModel.current_revision == EventRevisionModel.revision,
                ),
            )
            .order_by(EventModel.id.asc())
            .where(EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY)
        )

        if after_uuid is not None:
            stmt = stmt.where(EventModel.id > after_uuid)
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
            encode_event_cursor(page_revs[-1].event_id) if has_more and page_revs else None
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
            [
                (str(i.id), i.revision, i.last_verified_at, len(i.sources), i.booking_url)
                for i in items
            ],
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
            .where(EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY)
        )
        rev = (await self.session.execute(stmt)).scalar_one_or_none()
        if rev is None:
            raise ServiceError(404, "event_not_found", f"Event '{event_id}' not found")

        obs_map = await self._load_supporting_map([(rev.event_id, rev.revision)])
        wire = _revision_to_event_wire(rev, obs_map.get((rev.event_id, rev.revision), []))
        etag = compute_strong_etag(
            API_VERSION,
            "get_event",
            str(wire.id),
            wire.revision,
            wire.last_verified_at,
            wire.booking_url,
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
            await self.session.execute(
                select(EventModel)
                .join(
                    EventRevisionModel,
                    and_(
                        EventRevisionModel.event_id == EventModel.id,
                        EventRevisionModel.revision == EventModel.current_revision,
                    ),
                )
                .where(
                    EventModel.id == event_id,
                    EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY,
                )
            )
        ).scalar_one_or_none()
        if ev is None:
            raise ServiceError(404, "event_not_found", f"Event '{event_id}' not found")

        boundary_rev = decode_revision_cursor(cursor, order) if cursor else None
        stmt = select(EventRevisionModel).where(
            EventRevisionModel.event_id == event_id,
            EventRevisionModel.revision <= ev.current_revision,
            EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY,
        )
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
        stmt = (
            select(EventRevisionModel)
            .join(
                EventModel,
                and_(
                    EventModel.id == EventRevisionModel.event_id,
                    EventModel.current_revision == EventRevisionModel.revision,
                ),
            )
            .order_by(EventModel.id.asc())
            .where(EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY)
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
            [item.bookingChannel for item in projected],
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
            select(EventNotificationModel, EventRevisionModel.decided_by)
            .join(EventModel, EventModel.id == EventNotificationModel.event_id)
            .join(
                EventRevisionModel,
                and_(
                    EventRevisionModel.event_id == EventModel.id,
                    EventRevisionModel.revision == EventModel.current_revision,
                ),
            )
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

        # Advance over the raw window, even if every payload has been withdrawn.
        rows = list((await self.session.execute(stmt)).all())
        has_more = len(rows) > limit
        page_rows = rows[:limit]
        next_seq = page_rows[-1][0].seq if page_rows else since_seq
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
                # Also redact legacy rows created before link-free notifications.
                payload={**(r.payload or {}), "booking_url": None},
                created_at=format_rfc3339(r.created_at),
            )
            for r, decided_by in page_rows
            if decided_by != ADMIN_WITHDRAW_DECIDED_BY and not r.payload.get("withdrawn")
        ]
        etag = compute_strong_etag(
            API_VERSION,
            "notifications-no-links",
            since_seq,
            [t.value for t in types] if types else [],
            str(event_id) if event_id else None,
            limit,
            next_seq,
            has_more,
            [(i.seq, str(i.notification_id)) for i in items],
        )
        return NotificationFeedWire(items=items, next_seq=next_seq, has_more=has_more), etag

    async def list_event_changes(
        self,
        *,
        since_seq: int = 0,
        limit: int = 50,
    ) -> tuple[EventChangesFeedWire, str]:
        """Return a bounded window of public snapshots and withdrawn IDs for iOS sync."""
        head_seq = int(
            (
                await self.session.scalar(
                    select(func.coalesce(func.max(EventNotificationModel.seq), 0))
                )
            )
            or 0
        )
        if since_seq > head_seq:
            raise ServiceError(409, "invalid_change_cursor", "Cursor exceeds the committed head")
        stmt = (
            select(EventNotificationModel)
            # A commit between the two READ COMMITTED statements belongs to
            # the next poll. Never advertise a cursor past this page's head.
            .where(EventNotificationModel.seq > since_seq, EventNotificationModel.seq <= head_seq)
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
                    .where(
                        EventModel.id.in_(event_ids),
                        EventRevisionModel.decided_by != ADMIN_WITHDRAW_DECIDED_BY,
                    )
                )
            )
            .scalars()
            .all()
        )
        rev_by_event = {r.event_id: r for r in revs}
        removed_event_ids = [event_id for event_id in event_ids if event_id not in rev_by_event]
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
            [i.model_dump(mode="json") for i in items],
            [str(event_id) for event_id in removed_event_ids],
        )
        return (
            EventChangesFeedWire(
                items=items,
                removed_event_ids=removed_event_ids,
                next_seq=next_seq,
                head_seq=head_seq,
                has_more=has_more,
            ),
            etag,
        )

    async def get_scheduler_health(self) -> SchedulerHealthWire:
        """Compute live per-source scheduler health, 304 hit rate, and P50/P95 latency."""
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

        cutoff = datetime.now(UTC) - timedelta(hours=24)
        runs = list(
            (
                await self.session.execute(
                    select(SchedulerRunLogModel).where(SchedulerRunLogModel.started_at >= cutoff)
                )
            )
            .scalars()
            .all()
        )
        total_runs = len(runs)
        total_304 = sum(1 for r in runs if r.http_304_hits > 0)
        hit_rate = (total_304 / total_runs) if total_runs > 0 else 0.0
        latencies = sorted(r.duration_ms for r in runs if r.duration_ms > 0)
        p50 = latencies[len(latencies) // 2] if latencies else None
        p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None

        source_items: list[SourceHealthItemWire] = []
        alerts: list[str] = []
        healthy_cnt = 0
        degraded_cnt = 0
        backoff_cnt = 0
        circuit_cnt = 0
        enabled_cnt = 0
        now_utc = datetime.now(UTC)

        for src, st in src_rows:
            if src.enabled:
                enabled_cnt += 1
            health = st.health_status if st is not None else "healthy"
            interval = st.poll_interval_seconds if st else (src.poll_interval_minutes or 60) * 60
            last_success = st.last_success_at if st else None
            if not src.enabled:
                health = "paused"
            if health == "healthy" and (
                last_success is None or now_utc - last_success > timedelta(seconds=2 * interval)
            ):
                health = "degraded"
                reason = "never_succeeded" if last_success is None else "heartbeat_overdue"
                alerts.append(f"{src.id}: degraded ({reason})")
                degraded_cnt += 1
            elif health == "healthy":
                healthy_cnt += 1
            elif health == "degraded":
                degraded_cnt += 1
                alerts.append(f"{src.id}: degraded ({st.last_error_code if st else 'unknown'})")
            elif health == "backoff":
                backoff_cnt += 1
                alerts.append(f"{src.id}: backoff ({st.last_error_code if st else 'unknown'})")
            elif health == "circuit_open":
                circuit_cnt += 1
                alerts.append(
                    f"{src.id}: circuit_open ({st.last_error_code if st else 'unknown'})"
                )

            source_items.append(
                SourceHealthItemWire(
                    source_id=src.id,
                    publisher=src.publisher,
                    tier=src.tier,
                    enabled=src.enabled,
                    health_status=health,
                    priority=st.priority if st is not None else 50,
                    poll_interval_seconds=interval,
                    next_run_at=format_rfc3339(st.next_run_at if st is not None else now_utc),
                    last_run_at=format_rfc3339(st.last_run_at) if st and st.last_run_at else None,
                    last_success_at=(
                        format_rfc3339(st.last_success_at) if st and st.last_success_at else None
                    ),
                    last_error_code=st.last_error_code if st else None,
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

        overall: Literal["healthy", "degraded", "idle"]
        if enabled_cnt == 0:
            overall = "idle"
        elif healthy_cnt < enabled_cnt:
            overall = "degraded"
        else:
            overall = "healthy"

        return SchedulerHealthWire(
            status=overall,
            total_sources=len(src_rows),
            enabled_sources=enabled_cnt,
            healthy_sources=healthy_cnt,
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
        if checkpoint_payload is not None:
            merged_cp = dict(sched_state.checkpoint or {})
            # External producers never configure HTTP fetch targets or validators.
            reserved = {"target_url", "etag", "last_modified", "content_sha256"}
            merged_cp.update({k: v for k, v in checkpoint_payload.items() if k not in reserved})
            sched_state.checkpoint = merged_cp

        if run_in.status == "failed":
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
            source_url=obs_in.source_url,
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

        # 7. Load candidate canonical events for 4-stage resolution
        candidates = await self._load_candidate_records(source.id, obs_row.external_key, facts)
        # The alias lock serializes competing ledgers. Equal timestamps carry
        # no ordering information, even if both Muse payloads passed review.
        same_time_conflict = False
        if source.id in REVIEWED_FEEDS and editorial_approval:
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
            authoritative_first_party=(
                source.id not in REVIEWED_FEEDS or editorial_approval
            ),
        )
        now_utc = datetime.now(UTC)

        if decision.state is ResolutionState.NEEDS_REVIEW:
            obs_row.state = ResolutionState.NEEDS_REVIEW.value
            obs_row.event_id = None
            obs_row.decided_by = "resolver-v1.1"
            obs_row.decided_at = now_utc
            obs_row.decision_note = decision.reason
            review_task = ResolutionReviewTaskModel(
                id=uuid.uuid4(),
                observation_id=obs_row.id,
                candidate_event_ids=list(decision.candidate_event_ids),
                conflict_code=decision.conflict_code or "manual_review_required",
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
            obs_row.decided_by = "resolver-v1.1"
            obs_row.decided_at = now_utc
            obs_row.decision_note = decision.reason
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
                ext=ext_fields,
                primary_observation_id=obs_row.id,
                published_at=now_utc,
                decided_by="resolver-v1.1",
                reason=decision.reason,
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

        from paddock_service.intelligence import effective_authority_rank

        in_rank = effective_authority_rank(
            AuthorityTier(source.tier), merged.kind, merged.activity_category
        )
        ex_rank = effective_authority_rank(
            AuthorityTier(primary_src.tier), merged.kind, merged.activity_category
        )
        same_alias_source = source.id == primary_src.id
        incoming_wins = same_alias_source or in_rank <= ex_rank
        supplied = obs_in.facts.model_fields_set
        merged_ext = merge_extended_fields(
            existing=current_rev_row,
            incoming=ext_fields,
            incoming_wins=incoming_wins,
            explicit_status="booking_status" in supplied,
        )
        # A status observation and its destination belong together. Never borrow
        # an old sale for a new schedule, a reopening or an explicit clear.
        previous = _model_to_facts(current_rev_row)
        moved = any(
            getattr(merged, field) != getattr(previous, field)
            for field in (
                "start_date", "end_date", "starts_at", "ends_at", "time_zone",
                "location", "booking_at", "lifecycle",
            )
        ) or (merged_ext.venue, merged_ext.region) != (
            current_rev_row.venue, current_rev_row.region
        )
        url = None if moved else previous.booking_url
        if incoming_wins and supplied.intersection({"booking_status", "booking_url"}):
            url = facts.booking_url
        merged = replace(
            merged,
            booking_url=booking_entry(
                merged.lifecycle, merged_ext.booking_status, url,
                merged_ext.official_announcement_url,
            ),
        )
        ext_changed = extended_fields_changed(current_rev_row, merged_ext)

        if late or decision.action == "attach_supporting_only" or (
            merged == previous and not ext_changed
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
            booking_url=booking_entry(
                facts.lifecycle, ext.booking_status, facts.booking_url,
                ext.official_announcement_url,
            ),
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
