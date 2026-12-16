"""Source-scoped Bearer token authentication (SHA-256 hashed, revocable, scoped)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from paddock_service.intelligence import hash_producer_token
from paddock_service.models import ProducerTokenModel, SourceModel

DEFAULT_PRODUCER_SCOPES: frozenset[str] = frozenset(
    {"observations:write", "runs:write", "receipts:read"}
)
ALLOWED_MINT_PRODUCER_SCOPES: frozenset[str] = frozenset(
    {"observations:write", "runs:write", "producer_runs:write", "receipts:read"}
)
_SCOPE_EQUIVALENTS: dict[str, frozenset[str]] = {
    "runs:write": frozenset({"runs:write", "producer_runs:write"}),
    "producer_runs:write": frozenset({"producer_runs:write", "runs:write"}),
}
_EXTRA_SOURCE_SCOPE_PREFIX = "source:"
ADMIN_REVIEW_READ_SCOPES: frozenset[str] = frozenset(
    {"reviews:admin", "reviews:read", "reviews:resolve", "admin"}
)
ADMIN_REVIEW_WRITE_SCOPES: frozenset[str] = frozenset(
    {"reviews:admin", "reviews:resolve", "admin"}
)


class AuthError(Exception):
    """Raised on 401 Unauthorized or 403 Forbidden producer credentials."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class AuthenticatedProducer:
    """Resolved producer identity from SHA-256 bearer token lookup."""

    token_sha256: str
    sources_by_id: dict[str, SourceModel]
    scopes_by_source: dict[str, frozenset[str]] | None = None
    token_id: uuid.UUID | None = None

    def _scopes_for(self, source_id: str) -> frozenset[str]:
        if self.scopes_by_source is None:
            return DEFAULT_PRODUCER_SCOPES
        return self.scopes_by_source.get(source_id, frozenset())

    def authorize_write(
        self,
        target_source_id: str,
        *,
        required_scope: str = "observations:write",
    ) -> SourceModel:
        """Verify producer is bound to `target_source_id`, enabled, and holds scope (else 403)."""
        source = self.sources_by_id.get(target_source_id)
        if source is None:
            raise AuthError(
                403,
                "forbidden_source",
                f"Producer token is not authorized to submit observations for '{target_source_id}'",
            )
        if not source.enabled:
            raise AuthError(
                403,
                "source_disabled",
                f"Source '{target_source_id}' is currently disabled",
            )
        accepted = _SCOPE_EQUIVALENTS.get(required_scope, frozenset({required_scope}))
        if not (self._scopes_for(target_source_id) & accepted):
            raise AuthError(
                403,
                "insufficient_scope",
                f"Producer token lacks required scope '{required_scope}'",
            )
        return source

    def can_read_source(
        self,
        source_id: str,
        *,
        required_scope: str = "receipts:read",
    ) -> bool:
        """Return True iff `source_id` is enabled in caller scope and holds read scope."""
        source = self.sources_by_id.get(source_id)
        if source is None or not source.enabled:
            return False
        return required_scope in self._scopes_for(source_id)

    def has_admin_write_scope(self) -> bool:
        """Return True iff caller holds admin/review-write scope on an active principal."""
        if self.scopes_by_source is not None and "__admin__" in self.scopes_by_source:
            if self.scopes_by_source["__admin__"] & ADMIN_REVIEW_WRITE_SCOPES:
                return True
        for src_id, src in self.sources_by_id.items():
            if src.enabled and (self._scopes_for(src_id) & ADMIN_REVIEW_WRITE_SCOPES):
                return True
        return False

    def authorize_review_access(self, *, write: bool = False) -> str:
        """Verify caller holds admin/review scope on an enabled source or admin principal."""
        allowed = ADMIN_REVIEW_WRITE_SCOPES if write else ADMIN_REVIEW_READ_SCOPES
        if self.scopes_by_source is not None and "__admin__" in self.scopes_by_source:
            if self.scopes_by_source["__admin__"] & allowed:
                return "admin-token"
        for src_id, src in self.sources_by_id.items():
            if not src.enabled:
                continue
            if self._scopes_for(src_id) & allowed:
                return f"token:{self.token_id}" if self.token_id else f"source:{src_id}"
        req = "reviews:resolve" if write else "reviews:read"
        raise AuthError(
            403,
            "insufficient_scope",
            f"Bearer token lacks required admin review scope ('{req}' or 'reviews:admin')",
        )


def extract_bearer_token(authorization: str | None = Header(default=None)) -> str:
    """Extract non-empty Bearer token from Authorization header or raise 401."""
    if not authorization:
        raise AuthError(401, "missing_token", "Authorization: Bearer <token> header is required")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthError(401, "invalid_auth_scheme", "Authorization header must use Bearer scheme")
    return parts[1].strip()


async def authenticate_producer(
    session: AsyncSession,
    raw_token: str,
) -> AuthenticatedProducer:
    """Look up SHA-256 token digest in `producer_token` with `source.token_sha256` fallback."""
    digest = hash_producer_token(raw_token)
    now_utc = datetime.now(UTC)

    # 1. Primary lookup: revocable, scoped `paddock.producer_token`
    row = (
        await session.execute(
            select(ProducerTokenModel, SourceModel)
            .join(SourceModel, SourceModel.id == ProducerTokenModel.source_id)
            .where(ProducerTokenModel.token_sha256 == digest)
        )
    ).first()
    if row is not None:
        token_row, source_row = row
        if token_row.revoked_at is not None:
            raise AuthError(401, "token_revoked", "Producer bearer token has been revoked")
        if token_row.expires_at is not None and token_row.expires_at <= now_utc:
            raise AuthError(401, "token_expired", "Producer bearer token has expired")
        token_row.last_used_at = now_utc
        await session.flush()
        raw_scopes = [str(s).strip() for s in (token_row.scopes or []) if str(s).strip()]
        cap_scopes = frozenset(
            s for s in raw_scopes if not s.startswith(_EXTRA_SOURCE_SCOPE_PREFIX)
        )
        extra_source_ids = [
            s[len(_EXTRA_SOURCE_SCOPE_PREFIX) :]
            for s in raw_scopes
            if s.startswith(_EXTRA_SOURCE_SCOPE_PREFIX)
            and s[len(_EXTRA_SOURCE_SCOPE_PREFIX) :]
            and s[len(_EXTRA_SOURCE_SCOPE_PREFIX) :] != source_row.id
        ]
        sources_by_id: dict[str, SourceModel] = {source_row.id: source_row}
        if extra_source_ids:
            extra_rows = (
                await session.execute(
                    select(SourceModel).where(SourceModel.id.in_(extra_source_ids))
                )
            ).scalars().all()
            for extra_src in extra_rows:
                sources_by_id[extra_src.id] = extra_src
        return AuthenticatedProducer(
            token_sha256=digest,
            sources_by_id=sources_by_id,
            scopes_by_source={sid: cap_scopes for sid in sources_by_id},
            token_id=token_row.id,
        )

    # 2. Backward-compatible fallback: legacy single digest on `paddock.source.token_sha256`
    result = await session.execute(select(SourceModel).where(SourceModel.token_sha256 == digest))
    matched = list(result.scalars().all())
    if not matched:
        raise AuthError(401, "invalid_token", "Invalid producer bearer token")
    return AuthenticatedProducer(
        token_sha256=digest,
        sources_by_id={src.id: src for src in matched},
        scopes_by_source={src.id: DEFAULT_PRODUCER_SCOPES for src in matched},
    )
