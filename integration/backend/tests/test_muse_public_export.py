"""Supervised handoff only. Never accept a queue, original ID or unreviewed facts."""

import hashlib
import json
from pathlib import Path

import pytest

from tests.test_muse_direct import REVIEW, simulate_sender

PUBLIC_SHA = "f3302300880af5773d0b1c58a0f5656a499a1350e4b093dd384fef4a008b66d2"


def public_facts(public: str) -> dict[str, str]:
    # The digest was provided by the exporting thread, independently of REVIEW.
    if not public or len(public) > 4096 or hashlib.sha256(public.encode()).hexdigest() != PUBLIC_SHA:
        raise ValueError("unrecognized public export")
    fields = json.loads(public)
    if fields != REVIEW:
        raise ValueError("public facts changed since review")
    return fields


async def import_export(public: str, inbox: Path) -> str:
    if inbox.exists():
        raise ValueError("expected empty inbox")
    digest = await simulate_sender(inbox, fields=public_facts(public))
    print("PUBLIC_EXPORT_RECEIVED", PUBLIC_SHA, "local_receipts=202,200", flush=True)
    return digest


async def test_accept_exact_reviewed_facts_only(tmp_path: Path) -> None:
    sample = json.dumps(REVIEW, sort_keys=True, separators=(",", ":"))
    assert public_facts(sample) == REVIEW
    for invalid in (
        "", sample + " ", sample.replace("feverup.com", "example.invalid"),
        sample[:-1] + ',"delivery_id":"forbidden"}', "x" * 4097,
    ):
        with pytest.raises(ValueError):
            public_facts(invalid)
    inbox = tmp_path / "inbox"
    digest = await import_export(sample, inbox)
    assert digest == hashlib.sha256(inbox.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        await import_export(sample, inbox)
