from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from runtime_security import atomic_json, redact_text, run_process

RISK_ORDER = {"read-only": 0, "local-write": 1, "external-write": 2, "destructive": 3}


def load_toml(path: Path) -> dict[str, Any]:
    import tomllib

    if not path.is_file():
        raise FileNotFoundError(f"Missing TOML: {path}")
    with path.open("rb") as handle:
        return tomllib.load(handle)


def project_root(path: Path) -> Path:
    current = path.expanduser().resolve()
    current = current.parent if current.is_file() else current
    for candidate in [current, *current.parents]:
        if (candidate / ".harness" / "project.toml").is_file():
            return candidate
    raise FileNotFoundError("Cannot locate .harness/project.toml")


def fingerprint(returncode: int, stderr: str, stdout: str = "") -> str:
    text, _ = redact_text(stderr or stdout)
    tail = "\n".join(text.splitlines()[-80:])
    return hashlib.sha256(f"{returncode}\n{tail}".encode("utf-8")).hexdigest()[:20]


__all__ = [
    "RISK_ORDER",
    "atomic_json",
    "fingerprint",
    "load_toml",
    "project_root",
    "run_process",
]
