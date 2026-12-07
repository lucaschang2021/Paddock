"""Multimodal and multi-source conflict detection & raw evidence preservation."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from acquirers.instagram.base import assert_allowed_platform_url


def _canonical_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple, set)):
        return "|".join(sorted(_canonical_value(v) for v in value))
    return " ".join(str(value).strip().lower().split())


def compute_evidence_sha256(
    *,
    source_id: str,
    field: str,
    value: Any,
    source_url: str,
    observed_at: datetime,
) -> str:
    """Compute deterministic SHA-256 over a raw claim for conflict_evidence provenance."""
    raw = (
        f"{source_id}|{field}|{value!s}|{source_url}|"
        f"{observed_at.astimezone(UTC).isoformat()}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class FieldClaim:
    """A single raw field observation emitted by one modality or source."""

    source_id: str
    field: str
    value: Any
    source_url: str
    observed_at: datetime
    evidence_sha256: str | None = None
    authority_rank: int = 50
    modality: str = "unknown"

    def resolved_sha256(self) -> str:
        if self.evidence_sha256 and len(self.evidence_sha256) == 64:
            return self.evidence_sha256
        return compute_evidence_sha256(
            source_id=self.source_id,
            field=self.field,
            value=self.value,
            source_url=self.source_url,
            observed_at=self.observed_at,
        )


@dataclass(frozen=True, slots=True)
class ConflictEvidence:
    """Serializable conflict evidence item stored in v1.2 event_revision.conflict_evidence."""

    source_id: str
    field: str
    value: str
    source_url: str
    observed_at: str
    evidence_sha256: str

    def to_dict(self) -> dict[str, str]:
        return {
            "source_id": self.source_id,
            "field": self.field,
            "value": self.value,
            "source_url": self.source_url,
            "observed_at": self.observed_at,
            "evidence_sha256": self.evidence_sha256,
        }


@dataclass(frozen=True, slots=True)
class ConflictCheckResult:
    """Outcome of comparing multiple claims for a single event field."""

    field: str
    resolved_value: Any
    has_conflict: bool
    evidence: tuple[ConflictEvidence, ...]
    requires_review: bool


class ConflictGuard:
    """Detects disagreements across sources/modalities and preserves all raw claims."""

    GUARDED_FIELDS: tuple[str, ...] = (
        "title",
        "organizer",
        "venue",
        "region",
        "start_date",
        "end_date",
        "starts_at",
        "ends_at",
        "booking_url",
        "booking_status",
        "lifecycle",
    )

    def evaluate_field(self, field: str, claims: Sequence[FieldClaim]) -> ConflictCheckResult:
        """Compare claims for one field; preserve all raw claims if values disagree."""
        non_empty = [c for c in claims if c.value is not None and _canonical_value(c.value) != ""]
        if not non_empty:
            return ConflictCheckResult(
                field=field,
                resolved_value=None,
                has_conflict=False,
                evidence=(),
                requires_review=False,
            )

        ranked = sorted(
            non_empty,
            key=lambda c: (
                -c.authority_rank,
                -c.observed_at.astimezone(UTC).timestamp(),
                c.source_id,
            ),
        )
        distinct_canonical = {_canonical_value(c.value) for c in ranked}

        if len(distinct_canonical) <= 1:
            return ConflictCheckResult(
                field=field,
                resolved_value=ranked[0].value,
                has_conflict=False,
                evidence=(),
                requires_review=False,
            )

        evidence_items: list[ConflictEvidence] = []
        seen_evidence: set[tuple[str, str, str]] = set()
        for claim in ranked:
            assert_allowed_platform_url(claim.source_url)
            val_str = (
                claim.value.isoformat()
                if isinstance(claim.value, (date, datetime))
                else str(claim.value)
            )
            obs_str = claim.observed_at.astimezone(UTC).isoformat()
            dedup_key = (claim.source_id, field, val_str)
            if dedup_key in seen_evidence:
                continue
            seen_evidence.add(dedup_key)
            evidence_items.append(
                ConflictEvidence(
                    source_id=claim.source_id,
                    field=field,
                    value=val_str,
                    source_url=claim.source_url,
                    observed_at=obs_str,
                    evidence_sha256=claim.resolved_sha256(),
                )
            )

        return ConflictCheckResult(
            field=field,
            resolved_value=ranked[0].value,
            has_conflict=True,
            evidence=tuple(evidence_items),
            requires_review=True,
        )

    def evaluate_all(
        self,
        claims_by_field: dict[str, Sequence[FieldClaim]],
        *,
        fields: Iterable[str] | None = None,
    ) -> tuple[dict[str, Any], list[ConflictEvidence], bool]:
        """Evaluate all fields -> (resolved_fields, all_conflict_evidence, requires_review)."""
        target_fields = tuple(fields) if fields is not None else tuple(claims_by_field.keys())
        resolved: dict[str, Any] = {}
        all_evidence: list[ConflictEvidence] = []
        requires_review = False

        for fname in target_fields:
            outcome = self.evaluate_field(fname, claims_by_field.get(fname, ()))
            if outcome.resolved_value is not None:
                resolved[fname] = outcome.resolved_value
            if outcome.has_conflict:
                all_evidence.extend(outcome.evidence)
                requires_review = True

        return resolved, all_evidence, requires_review
