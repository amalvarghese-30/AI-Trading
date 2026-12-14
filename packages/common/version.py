"""Build/deployment Git commit resolution without exposing secrets."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def resolve_git_commit() -> str:
    env_val = os.environ.get("APP_COMMIT", "").strip()
    if env_val and env_val not in ("phase6", "unknown"):
        return env_val
    for candidate in (Path("/app/.build_commit"), Path(".build_commit")):
        if candidate.is_file():
            txt = candidate.read_text(encoding="utf-8").strip()
            if txt:
                return txt
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL, text=True).strip()
        if out:
            return out
    except Exception:
        pass
    return "unknown"
