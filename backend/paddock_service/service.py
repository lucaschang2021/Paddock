"""Transactional PostgreSQL persistence & Event Intelligence orchestration service."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal, cast

import structlog
from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from paddock_service import API_VERSION
from paddock_service.auth import AuthenticatedProducer
from paddock_service.intelligence import (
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
    EventRevisionModel,
    ObservationModel,
    ResolutionReviewTaskModel,
    SourceFetchFailureModel,
    SourceModel,
    SupportingObservationModel,
)
from paddock_service.schemas import (
    AttributionWire,
    CoordinatesWire,
    EventPageWire,
    EventRevisionPageWire,
    EventRevisionWire,
    EventWire,
    IOSDropEventWire,
    ObservationIn,
    PricingWire,
    ReceiptWire,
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
    return EventFacts(
        kind=f.kind,
        activity_category=category,
        lifecycle=f.lifecycle,
        title=f.title.strip(),
        organizer=f.organizer.strip() if f.organizer and f.organizer.strip() else f.organizer,
        team=f.team,
        location=f.location.strip() if f.location else None,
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
    observations: Sequence[ObservationModel],
) -> tuple[list[AttributionWire], str | None]:
    """Deduplicate supporting observations by source_id (newest per source) + max verified."""
    if not observations:
        return [], None
    latest_verified = max(obs.observed_at for obs in observations)
    by_source: dict[str, ObservationModel] = {}
    for obs in sorted(observations, key=lambda o: (o.observed_at, str(o.id))):
        prev = by_source.get(obs.source_id)
        if prev is None or obs.observed_at >= prev.observed_at:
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
    sources, last_verified_at = _build_attributions(observations)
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
        title=rev.title,
        organizer=rev.organizer,
        team=TeamLivery(rev.team) if rev.team else None,
        location=rev.location,
        start_date=rev.start_date,
        end_date=rev.end_date,
        starts_at=format_rfc3339(rev.starts_at) if rev.starts_at else None,
        ends_at=format_rfc3339(rev.ends_at) if rev.ends_at else None,
        time_zone=rev.time_zone,
        booking_at=format_rfc3339(rev.booking_at) if rev.booking_at else None,
        booking_channel=rev.booking_channel,
        booking_url=rev.booking_url,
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
            ver_res = await self.session.execute(
                text("SELECT version_num FROM public.alembic_version LIMIT 1")
            )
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
        )
        if activity_category is not None:
            stmt = stmt.where(EventRevisionModel.activity_category == activity_category.value)
        if non_race_only:
            stmt = stmt.where(EventRevisionModel.kind != EventKind.RACE_WEEKEND.value)
        stmt = stmt.limit(limit)

        revs = list((await self.session.execute(stmt)).scalars().all())
        obs_map = await self._load_supporting_map([(r.event_id, r.revision) for r in revs])
        projected = [
            project_ios_drop_event(r, obs_map.get((r.event_id, r.revision), [])) for r in revs
        ]
        etag = compute_strong_etag(
            API_VERSION,
            "ios_drop_events",
            limit,
            activity_category,
            non_race_only,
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
        return ReceiptWire(
            observation_id=obs.id,
            state=ResolutionState(obs.state),
            event_id=obs.event_id,
            review_task_id=review_task_id,
        )

    async def submit_observation(
        self,
        *,
        producer: AuthenticatedProducer,
        idempotency_key: str,
        raw_payload: Mapping[str, Any],
        obs_in: ObservationIn,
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
        decision = resolve_observation(
            source_id=source.id,
            source_tier=AuthorityTier(source.tier),
            external_key=obs_row.external_key,
            observed_at=obs_row.observed_at,
            facts=facts,
            existing_events=candidates,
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

        obs_row.state = ResolutionState.APPLIED.value
        obs_row.event_id = locked_event.id
        obs_row.decided_by = "resolver-v1.1"
        obs_row.decided_at = now_utc
        obs_row.decision_note = decision.reason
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

        if decision.action in (
            "noop_unchanged",
            "attach_supporting_only",
            "merge_alias_attach_only",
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

        # Determine authoritative primary_observation_id for the new revision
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
        chosen_primary_obs_id = (
            obs_row.id if in_rank <= ex_rank else current_rev_row.primary_observation_id
        )

        new_rev_row = self._build_revision_model(
            event_id=locked_event.id,
            revision=next_rev,
            facts=merged,
            primary_observation_id=chosen_primary_obs_id,
            published_at=now_utc,
            decided_by="resolver-v1.1",
            reason=decision.reason,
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
            parent_event_id=facts.parent_event_id,
            title=facts.title,
            organizer=facts.organizer,
            location=facts.location,
            start_date=facts.start_date,
            end_date=facts.end_date,
            starts_at=facts.starts_at,
            ends_at=facts.ends_at,
            time_zone=facts.time_zone,
            booking_at=facts.booking_at,
            booking_channel=facts.booking_channel,
            booking_url=facts.booking_url,
            team=facts.team.value if facts.team else None,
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
