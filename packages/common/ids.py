from __future__ import annotations

import secrets
import time
import uuid

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32


def _encode(value: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(out))


def new_ulid() -> str:
    """Return a lexicographically sortable ULID (26 Crockford base32 chars)."""

    timestamp_ms = int(time.time() * 1000)
    randomness = secrets.randbits(80)
    return _encode(timestamp_ms, 10) + _encode(randomness, 16)


def new_id(prefix: str) -> str:
    """Create a prefixed, time-sortable identifier.

    Example: ``new_id("sig") -> "sig_01JF..."`
    """

    if not prefix or not prefix.replace("_", "").isalnum():
        raise ValueError("id prefix must be alphanumeric/underscore")
    return f"{prefix}_{new_ulid()}"


def new_uuid() -> str:
    return str(uuid.uuid4())


def idempotency_key(*parts: str) -> str:
    """Deterministic idempotency key from stable parts.

    Uses SHA-256 so the key is stable across processes and never leaks the
    original values (which may include account identifiers).
    """

    import hashlib

    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return digest[:40]


def content_hash(payload: bytes) -> str:
    import hashlib

    return hashlib.sha256(payload).hexdigest()
