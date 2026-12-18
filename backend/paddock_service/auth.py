"""Source-scoped Bearer token authentication (SHA-256 hashed, zero plaintext storage)."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from paddock_service.intelligence import hash_producer_token
from paddock_service.models import SourceModel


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

    def authorize_write(self, target_source_id: str) -> SourceModel:
        """Verify producer is bound to `target_source_id` and source is enabled (else 403)."""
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
        return source

    def can_read_source(self, source_id: str) -> bool:
        """Return True iff `source_id` is in this producer's enabled source scope."""
        source = self.sources_by_id.get(source_id)
        return source is not None and source.enabled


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
    """Look up SHA-256 token digest in `paddock.source` (401 if unknown)."""
    digest = hash_producer_token(raw_token)
    result = await session.execute(select(SourceModel).where(SourceModel.token_sha256 == digest))
    matched = list(result.scalars().all())
    if not matched:
        raise AuthError(401, "invalid_token", "Invalid producer bearer token")
    return AuthenticatedProducer(
        token_sha256=digest,
        sources_by_id={src.id: src for src in matched},
    )
