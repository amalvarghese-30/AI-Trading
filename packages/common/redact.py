"""Secret redaction helpers.

No credential, token, PIN or account identifier may reach a log line, an HTTP
response, an LLM prompt or a persisted audit record. Everything that formats
arbitrary configuration or exception text goes through this module.
"""

from __future__ import annotations

import re
from typing import Any

SENSITIVE_KEY_HINTS: tuple[str, ...] = (
    "password",
    "passwd",
    "pin",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "client_id",
    "clientid",
    "client_code",
    "private_key",
    "authorization",
    "cookie",
    "session",
    "account_id",
    "accountid",
    "dhan_client_id",
    "totp",
    "otp",
)

REDACTED = "***REDACTED***"

#: Regex patterns covering the credential shapes used by MCX upstream providers.
_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(x-api-key\s*[:=]\s*)[^\s,;\"']+"),
    re.compile(r"(?i)(authorization\s*:\s*(?:bearer|basic)\s+)[^\s,;\"']+"),
    re.compile(r"(?i)(apiKey=)[^&\s,;\"']+"),
    re.compile(r"(?i)(access-token\s*[:=]\s*)[^\s,;\"']+"),
    re.compile(r"(?i)(pin\s*=\s*)[^\s&,;\"']+"),
    re.compile(r"(?i)(totp\s*=\s*)[^\s&,;\"']+"),
    # Generic JWT
    re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    # Bearer tokens appearing bare in text
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{12,}"),
)


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(hint in lowered for hint in SENSITIVE_KEY_HINTS)


def redact_text(text: str) -> str:
    """Redact credential-shaped substrings from free text."""

    if not text:
        return text
    redacted = text
    for pattern in _PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(lambda m: f"{m.group(1)}{REDACTED}", redacted)
        else:
            redacted = pattern.sub(REDACTED, redacted)
    return redacted


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact sensitive mapping keys and credential-shaped strings."""

    if _depth > 12:
        return "<max-depth>"
    if isinstance(value, dict):
        out: dict = {}
        for key, item in value.items():
            if isinstance(key, str) and is_sensitive_key(key):
                out[key] = REDACTED
            else:
                out[key] = redact_value(item, _depth=_depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def mask_secret(value: str | None, *, keep: int = 4) -> str:
    """Return a safe fingerprint of a secret (never the secret itself)."""

    if not value:
        return "<unset>"
    if len(value) <= keep:
        return "*" * len(value)
    return f"{'*' * (len(value) - keep)}{value[-keep:]}"
