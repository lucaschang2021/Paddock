"""Shared loopback test utilities."""

import ipaddress
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from scripts import muse_relay as relay

Json = dict[str, Any]


def seal(raw: Json) -> Json:
    content, key = relay.identity(raw)
    return dict(raw, content_hash=content, idempotency_key=key)


def queued(path: Path, event: Json, *, row: int = 1) -> Json:
    with closing(sqlite3.connect(path)) as c, c:
        c.execute("""CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY,event_id TEXT,
        content_hash TEXT,idempotency_key TEXT UNIQUE,status TEXT,attempts INTEGER DEFAULT 0,
        payload_json TEXT,created_at TEXT,delivered_at TEXT,last_error TEXT)""")
        c.execute(
            """INSERT INTO outbox(id,event_id,content_hash,idempotency_key,status,payload_json)
        VALUES(?,?,?,?,'queued',?) ON CONFLICT(id) DO UPDATE SET content_hash=excluded.content_hash,
        idempotency_key=excluded.idempotency_key,status='queued',payload_json=excluded.payload_json""",
            (row, event["event_id"], event["content_hash"],
             event["idempotency_key"], json.dumps(event)),
        )
    return next(entry for entry in relay.snapshot(path) if entry["row"] == row)


def cert(tmp: Path) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "loopback")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    pem, private = tmp / "local.pem", tmp / "key.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return pem, private


class LostReply(relay.Receiver):
    lost = False

    def request(self, path: str, payload: Json | None = None, proof: str = "") -> Json:
        data = super().request(path, payload, proof)
        if path == "/v1/observations" and not self.lost:
            self.lost = True
            raise TimeoutError
        return data
