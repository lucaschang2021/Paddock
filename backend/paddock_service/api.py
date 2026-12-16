"""FastAPI v1.2 HTTP router implementing Paddock Event Radar OpenAPI contract."""

from __future__ import annotations

import hmac
import json
import uuid
from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from paddock_service.auth import (
    ADMIN_REVIEW_WRITE_SCOPES,
    AuthenticatedProducer,
    AuthError,
    authenticate_producer,
    extract_bearer_token,
)
from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.intelligence import (
    ActivityCategory,
    EventKind,
    EventLifecycle,
    PaddockDomainError,
    TeamLivery,
    require_aware_datetime,
)
from paddock_service.schemas import (
    AdminBootstrapSourcesResponse,
    AdminMintTokenIn,
    AdminMintTokenResponse,
    AdminRevokeTokenResponse,
    AdminWithdrawEventIn,
    AdminWithdrawEventResponse,
    EventChangesFeedWire,
    EventPageWire,
    EventRevisionPageWire,
    EventWire,
    IOSDropEventWire,
    LivenessStatus,
    NotificationFeedWire,
    NotificationType,
    ObservationIn,
    ProducerRunIn,
    ProducerRunReceipt,
    ReadinessStatus,
    ReceiptWire,
    ReviewResolveIn,
    ReviewTaskListWire,
    ReviewTaskWire,
    SchedulerHealthWire,
    SourceCandidateListWire,
    SourceListWire,
)
from paddock_service.service import (
    EventFilterParams,
    PaddockService,
    ServiceError,
    if_none_match_hit,
)

router = APIRouter()


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    db_manager: DatabaseManager = request.app.state.db_manager
    async for session in db_manager.session():
        yield session


async def get_authenticated_producer(
    token: Annotated[str, Depends(extract_bearer_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthenticatedProducer:
    return await authenticate_producer(session, token)


_MIN_ADMIN_TOKEN_LENGTH = 32


async def require_strict_admin_token(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Fail-closed PADDOCK_ADMIN_TOKEN-only guard (503 unset/short, 401 bad, 403 producer)."""
    settings = get_app_settings(request)
    expected = settings.admin_token.get_secret_value() if settings.admin_token is not None else ""
    if len(expected) < _MIN_ADMIN_TOKEN_LENGTH:
        raise ServiceError(
            503,
            "admin_token_not_configured",
            "PADDOCK_ADMIN_TOKEN is not configured or shorter than 32 characters",
        )

    token = extract_bearer_token(authorization)
    if hmac.compare_digest(token, expected):
        return "admin-token"

    try:
        await authenticate_producer(session, token)
    except AuthError:
        raise AuthError(401, "invalid_token", "Invalid admin bearer token") from None

    raise AuthError(
        403,
        "forbidden_admin_only",
        "Endpoint requires PADDOCK_ADMIN_TOKEN; regular producer tokens are forbidden",
    )


async def get_review_admin(
    request: Request,
    token: Annotated[str, Depends(extract_bearer_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuthenticatedProducer:
    """Authenticate either dedicated PADDOCK_ADMIN_TOKEN or a scoped producer token."""
    settings = get_app_settings(request)
    if settings.admin_token is not None:
        expected = settings.admin_token.get_secret_value()
        if expected and hmac.compare_digest(token, expected):
            from paddock_service.intelligence import hash_producer_token

            return AuthenticatedProducer(
                token_sha256=hash_producer_token(token),
                sources_by_id={},
                scopes_by_source={"__admin__": ADMIN_REVIEW_WRITE_SCOPES},
            )
    return await authenticate_producer(session, token)


@router.get("/health/live", response_model=LivenessStatus, tags=["health"])
async def get_liveness(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> LivenessStatus:
    return LivenessStatus(
        status="ok",
        service=settings.service_name,
        version=settings.api_version,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessStatus,
    responses={503: {"model": ReadinessStatus}},
    tags=["health"],
)
async def get_readiness(
    settings: Annotated[Settings, Depends(get_app_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    svc = PaddockService(session)
    is_ready, db_state, head = await svc.check_readiness(settings.expected_migration_head)
    payload = ReadinessStatus(
        status="ready" if is_ready else "degraded",
        service=settings.service_name,
        version=settings.api_version,
        database="ok" if db_state == "ok" else "error",
        migration_head=head,
    )
    return JSONResponse(
        status_code=200 if is_ready else 503,
        headers={"X-Paddock-Review-Policy": "muse-hmac-v1"} if (
            settings.muse_review_key
            and len(settings.muse_review_key.get_secret_value().encode()) >= 32
        ) else {},
        content=payload.model_dump(mode="json"),
    )


@router.get("/v1/events", response_model=EventPageWire, tags=["events"])
async def list_events(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
    kind: Annotated[EventKind | None, Query()] = None,
    activity_category: Annotated[ActivityCategory | None, Query()] = None,
    lifecycle: Annotated[EventLifecycle | None, Query()] = None,
    team: Annotated[TeamLivery | None, Query()] = None,
    organizer: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    parent_event_id: Annotated[uuid.UUID | None, Query()] = None,
    starts_after: Annotated[date | None, Query()] = None,
    starts_before: Annotated[date | None, Query()] = None,
    has_booking: Annotated[bool | None, Query()] = None,
    updated_since: Annotated[datetime | None, Query()] = None,
    if_none_match: Annotated[
        str | None, Header(alias="If-None-Match", min_length=1, max_length=128)
    ] = None,
) -> Response | EventPageWire:
    try:
        require_aware_datetime(updated_since, "updated_since")
    except PaddockDomainError as exc:
        raise ServiceError(400, "invalid_updated_since", exc.message) from exc

    svc = PaddockService(session)
    params = EventFilterParams(
        limit=limit,
        cursor=cursor,
        kind=kind,
        activity_category=activity_category,
        lifecycle=lifecycle,
        team=team,
        organizer=organizer,
        parent_event_id=parent_event_id,
        starts_after=starts_after,
        starts_before=starts_before,
        has_booking=has_booking,
        updated_since=updated_since,
    )
    page, etag = await svc.list_events(params)
    if if_none_match_hit(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return page


@router.get("/v1/events/changes", response_model=EventChangesFeedWire, tags=["events"])
async def list_event_changes(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    since_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    if_none_match: Annotated[
        str | None, Header(alias="If-None-Match", min_length=1, max_length=128)
    ] = None,
) -> Response | EventChangesFeedWire:
    svc = PaddockService(session)
    feed, etag = await svc.list_event_changes(since_seq=since_seq, limit=limit)
    if if_none_match_hit(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return feed


@router.get("/v1/events/{event_id}", response_model=EventWire, tags=["events"])
async def get_event(
    event_id: Annotated[uuid.UUID, Path()],
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    if_none_match: Annotated[
        str | None, Header(alias="If-None-Match", min_length=1, max_length=128)
    ] = None,
) -> Response | EventWire:
    svc = PaddockService(session)
    event_wire, etag = await svc.get_event(event_id)
    if if_none_match_hit(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return event_wire


@router.get(
    "/v1/events/{event_id}/revisions",
    response_model=EventRevisionPageWire,
    tags=["events"],
)
async def list_event_revisions(
    event_id: Annotated[uuid.UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
    order: Annotated[Literal["asc", "desc"], Query()] = "asc",
) -> EventRevisionPageWire:
    svc = PaddockService(session)
    return await svc.list_event_revisions(event_id, limit=limit, cursor=cursor, order=order)


@router.get("/v1/sources", response_model=SourceListWire, tags=["sources"])
async def list_sources(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    tier: Annotated[int | None, Query(ge=1, le=5)] = None,
    enabled_only: Annotated[bool, Query()] = False,
) -> SourceListWire:
    svc = PaddockService(session)
    return await svc.list_sources(tier=tier, enabled_only=enabled_only)


@router.get("/v1/sources/candidates", response_model=SourceCandidateListWire, tags=["sources"])
async def list_source_candidates(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    verification_status: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
    platform: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> SourceCandidateListWire:
    svc = PaddockService(session)
    return await svc.list_source_candidates(
        verification_status=verification_status,
        platform=platform,
        limit=limit,
    )


@router.get("/v1/notifications", response_model=NotificationFeedWire, tags=["notifications"])
async def list_notifications(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    since_seq: Annotated[int, Query(ge=0)] = 0,
    types: Annotated[list[str] | None, Query()] = None,
    event_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    if_none_match: Annotated[
        str | None, Header(alias="If-None-Match", min_length=1, max_length=128)
    ] = None,
) -> Response | NotificationFeedWire:
    parsed_types: list[NotificationType] | None = None
    if types:
        parsed_types = []
        for raw_entry in types:
            for part in raw_entry.split(","):
                tok = part.strip()
                if not tok:
                    continue
                try:
                    parsed_types.append(NotificationType(tok))
                except ValueError as exc:
                    raise ServiceError(
                        400,
                        "invalid_notification_type",
                        f"Unsupported notification type '{tok}'",
                    ) from exc

    svc = PaddockService(session)
    feed, etag = await svc.list_notifications(
        since_seq=since_seq,
        types=parsed_types,
        event_id=event_id,
        limit=limit,
    )
    if if_none_match_hit(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return feed


@router.get("/v1/scheduler/health", response_model=SchedulerHealthWire, tags=["scheduler"])
async def get_scheduler_health(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SchedulerHealthWire:
    svc = PaddockService(session)
    return await svc.get_scheduler_health()


@router.get(
    "/v1/ios/drop-events",
    response_model=list[IOSDropEventWire],
    tags=["ios"],
)
async def list_ios_drop_events(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    activity_category: Annotated[ActivityCategory | None, Query()] = None,
    non_race_only: Annotated[bool, Query()] = False,
    preserve_null_team: Annotated[bool, Query()] = False,
    if_none_match: Annotated[
        str | None, Header(alias="If-None-Match", min_length=1, max_length=128)
    ] = None,
) -> Response | list[IOSDropEventWire]:
    svc = PaddockService(session)
    items, etag = await svc.list_ios_drop_events(
        limit=limit,
        activity_category=activity_category,
        non_race_only=non_race_only,
        preserve_null_team=preserve_null_team,
    )
    if if_none_match_hit(if_none_match, etag):
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return items


@router.post(
    "/v1/observations",
    response_model=ReceiptWire,
    status_code=202,
    tags=["observations"],
)
async def submit_observation(
    request: Request,
    producer: Annotated[AuthenticatedProducer, Depends(get_authenticated_producer)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ReceiptWire:
    if idempotency_key is None or not (1 <= len(idempotency_key.strip()) <= 128):
        raise ServiceError(
            400,
            "invalid_idempotency_key",
            "Idempotency-Key header is required and must be 1..128 non-blank characters",
        )
    clean_idem_key = idempotency_key.strip()

    raw_bytes = await request.body()
    try:
        raw_json: Any = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceError(400, "invalid_json", "Malformed UTF-8 JSON request body") from exc

    if not isinstance(raw_json, dict):
        raise ServiceError(400, "invalid_json", "Observation body must be a JSON object")

    raw_source_id = raw_json.get("source_id")
    if not isinstance(raw_source_id, str) or not raw_source_id.strip():
        raise ServiceError(422, "invalid_source_id", "source_id is required")

    # Enforce 403 source scope & enabled policy before body validation
    producer.authorize_write(raw_source_id)

    # Check idempotency conflict if this (source_id, idempotency_key) already exists
    from sqlalchemy import and_, select

    from paddock_service.intelligence import ResolutionState, compute_request_sha256
    from paddock_service.models import ObservationModel, ResolutionReviewTaskModel

    incoming_req_hash = compute_request_sha256(raw_json)
    existing = (
        await session.execute(
            select(ObservationModel).where(
                and_(
                    ObservationModel.source_id == raw_source_id,
                    ObservationModel.idempotency_key == clean_idem_key,
                )
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.request_sha256 != incoming_req_hash:
            raise ServiceError(
                409,
                "idempotency_conflict",
                f"Idempotency-Key '{clean_idem_key}' was already used with a different payload",
            )
        rev_task_id: uuid.UUID | None = None
        if existing.state == ResolutionState.NEEDS_REVIEW.value:
            rev_task_id = (
                await session.execute(
                    select(ResolutionReviewTaskModel.id).where(
                        ResolutionReviewTaskModel.observation_id == existing.id
                    )
                )
            ).scalar_one_or_none()
        await session.commit()
        return ReceiptWire(
            observation_id=existing.id,
            state=ResolutionState(existing.state),
            event_id=existing.event_id,
            review_task_id=rev_task_id,
        )

    try:
        obs_in = ObservationIn.model_validate(raw_json)
    except ValidationError as exc:
        first_err = exc.errors()[0] if exc.errors() else {"msg": "Invalid observation schema"}
        loc = ".".join(str(p) for p in first_err.get("loc", ()))
        msg = f"{loc}: {first_err.get('msg')}" if loc else str(first_err.get("msg"))
        raise ServiceError(422, "validation_error", msg) from exc

    svc = PaddockService(session)
    return await svc.submit_observation(
        producer=producer,
        idempotency_key=clean_idem_key,
        raw_payload=raw_json,
        obs_in=obs_in,
        editorial_approval=verify_review(
            get_app_settings(request), incoming_req_hash, request.headers.get("X-Paddock-Review")
        ),
    )


def verify_review(settings: Settings, digest: str, proof: str | None) -> bool:
    key = settings.muse_review_key
    if not proof or key is None or not proof.isascii() or len(proof) != 64:
        return False
    secret = key.get_secret_value().encode()
    if len(secret) < 32:
        return False
    expected = hmac.digest(secret, b"paddock:review:v1:" + digest.encode(), "sha256")
    return hmac.compare_digest(expected.hex(), proof)


@router.get(
    "/v1/observations/{observation_id}",
    response_model=ReceiptWire,
    tags=["observations"],
)
async def get_observation_receipt(
    observation_id: Annotated[uuid.UUID, Path()],
    producer: Annotated[AuthenticatedProducer, Depends(get_authenticated_producer)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ReceiptWire:
    svc = PaddockService(session)
    return await svc.get_observation_receipt(
        producer=producer,
        observation_id=observation_id,
    )


@router.post(
    "/v1/producer-runs",
    response_model=ProducerRunReceipt,
    status_code=202,
    tags=["runs"],
)
async def submit_producer_run(
    request: Request,
    producer: Annotated[AuthenticatedProducer, Depends(get_authenticated_producer)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ProducerRunReceipt:
    if idempotency_key is None or not (1 <= len(idempotency_key.strip()) <= 128):
        raise ServiceError(
            400,
            "invalid_idempotency_key",
            "Idempotency-Key header is required and must be 1..128 non-blank characters",
        )
    clean_idem_key = idempotency_key.strip()

    raw_bytes = await request.body()
    try:
        raw_json: Any = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceError(400, "invalid_json", "Malformed UTF-8 JSON request body") from exc

    if not isinstance(raw_json, dict):
        raise ServiceError(400, "invalid_json", "Producer run body must be a JSON object")

    raw_source_id = raw_json.get("source_id")
    if not isinstance(raw_source_id, str) or not raw_source_id.strip():
        raise ServiceError(422, "invalid_source_id", "source_id is required")

    producer.authorize_write(raw_source_id, required_scope="runs:write")

    try:
        run_in = ProducerRunIn.model_validate(raw_json)
    except ValidationError as exc:
        first_err = exc.errors()[0] if exc.errors() else {"msg": "Invalid producer run schema"}
        loc = ".".join(str(p) for p in first_err.get("loc", ()))
        msg = f"{loc}: {first_err.get('msg')}" if loc else str(first_err.get("msg"))
        raise ServiceError(422, "validation_error", msg) from exc

    svc = PaddockService(session)
    return await svc.submit_producer_run(
        producer=producer,
        idempotency_key=clean_idem_key,
        raw_payload=raw_json,
        run_in=run_in,
    )


@router.get(
    "/v1/producer-runs/{run_id}",
    response_model=ProducerRunReceipt,
    tags=["runs"],
)
async def get_producer_run_receipt(
    run_id: Annotated[uuid.UUID, Path()],
    producer: Annotated[AuthenticatedProducer, Depends(get_authenticated_producer)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProducerRunReceipt:
    svc = PaddockService(session)
    return await svc.get_producer_run_receipt(
        producer=producer,
        run_id=run_id,
    )


@router.get(
    "/v1/admin/reviews",
    response_model=ReviewTaskListWire,
    tags=["admin"],
)
async def list_admin_reviews(
    admin: Annotated[AuthenticatedProducer, Depends(get_review_admin)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status: Annotated[
        Literal["open", "resolved_linked", "resolved_created", "resolved_rejected", "all"],
        Query(),
    ] = "open",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ReviewTaskListWire:
    admin.authorize_review_access(write=False)
    svc = PaddockService(session)
    return await svc.list_review_tasks(status=status, limit=limit)


@router.post(
    "/v1/admin/reviews/{task_id}/resolve",
    response_model=ReviewTaskWire,
    tags=["admin"],
)
async def resolve_admin_review(
    task_id: Annotated[uuid.UUID, Path()],
    body: ReviewResolveIn,
    admin: Annotated[AuthenticatedProducer, Depends(get_review_admin)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ReviewTaskWire:
    admin.authorize_review_access(write=True)
    svc = PaddockService(session)
    return await svc.resolve_review_task(task_id=task_id, body=body)


@router.post(
    "/v1/admin/sources/bootstrap",
    response_model=AdminBootstrapSourcesResponse,
    tags=["admin"],
)
async def admin_bootstrap_sources(
    _admin: Annotated[str, Depends(require_strict_admin_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminBootstrapSourcesResponse:
    svc = PaddockService(session)
    return await svc.admin_bootstrap_default_sources()


@router.post(
    "/v1/admin/tokens",
    response_model=AdminMintTokenResponse,
    status_code=201,
    tags=["admin"],
)
async def admin_mint_producer_token(
    body: AdminMintTokenIn,
    _admin: Annotated[str, Depends(require_strict_admin_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminMintTokenResponse:
    svc = PaddockService(session)
    return await svc.mint_producer_token(body)


@router.post(
    "/v1/admin/tokens/{token_id}/revoke",
    response_model=AdminRevokeTokenResponse,
    tags=["admin"],
)
async def admin_revoke_producer_token(
    token_id: Annotated[uuid.UUID, Path()],
    _admin: Annotated[str, Depends(require_strict_admin_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminRevokeTokenResponse:
    svc = PaddockService(session)
    return await svc.revoke_producer_token(token_id)


@router.post(
    "/v1/admin/events/{event_id}/withdraw",
    response_model=AdminWithdrawEventResponse,
    tags=["admin"],
)
async def admin_withdraw_event(
    event_id: Annotated[uuid.UUID, Path()],
    _admin: Annotated[str, Depends(require_strict_admin_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    body: AdminWithdrawEventIn | None = None,
) -> AdminWithdrawEventResponse:
    svc = PaddockService(session)
    return await svc.withdraw_event(
        event_id=event_id,
        body=body or AdminWithdrawEventIn(),
    )
