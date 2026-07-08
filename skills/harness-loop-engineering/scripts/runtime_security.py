#!/usr/bin/env python3
"""Shared bounded process execution, redaction, path policy, and filesystem evidence."""

from __future__ import annotations

from dataclasses import dataclass, asdict
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import signal
import stat
import subprocess
import threading
import time
from typing import Any, Iterable
from urllib.parse import urlsplit, urlunsplit

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----.*?-----END [^-\n]*PRIVATE KEY-----", re.I | re.S),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+\-/]+=*"),
    re.compile(r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s]+"),
    re.compile(r"(?i)([?&](?:X-Amz-Signature|signature|sig|token|access_token|api_key|key)=)[^\s&#]+"),
]
SENSITIVE_OPTION = re.compile(
    r"(?i)^(?:--?)?(?:api[-_]?key|token|access[-_]?token|password|passwd|secret|credential|authorization)s?(?:=|$)"
)
SENSITIVE_ENV_NAME = re.compile(r"(?i)(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|CREDENTIAL|AUTHORIZATION)")


@dataclass(frozen=True)
class ProcessResult:
    argv: list[str]
    returncode: int
    timed_out: bool
    duration_seconds: float
    stdout_tail: list[str]
    stderr_tail: list[str]
    stdout_bytes: int
    stderr_bytes: int
    stdout_sha256: str
    stderr_sha256: str
    stdout_truncated: bool
    stderr_truncated: bool
    redactions: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sensitive_values_from_env(env: dict[str, str] | None = None) -> list[str]:
    source = os.environ if env is None else env
    values: list[str] = []
    for key, value in source.items():
        if SENSITIVE_ENV_NAME.search(key) and isinstance(value, str) and len(value) >= 6:
            values.append(value)
    return sorted(set(values), key=len, reverse=True)


def redact_text(text: str, extra_values: Iterable[str] = ()) -> tuple[str, int]:
    redactions = 0
    for value in sorted({v for v in extra_values if v and len(v) >= 6}, key=len, reverse=True):
        count = text.count(value)
        if count:
            text = text.replace(value, "<REDACTED>")
            redactions += count
    for pattern in SECRET_PATTERNS:
        def replacement(match: re.Match[str]) -> str:
            if match.lastindex:
                return (match.group(1) or "") + "<REDACTED>"
            return "<REDACTED>"
        text, count = pattern.subn(replacement, text)
        redactions += count
    return text, redactions


def sanitize_argv(argv: list[str], extra_values: Iterable[str] = ()) -> tuple[list[str], int]:
    clean: list[str] = []
    redactions = 0
    redact_next = False
    for value in argv:
        if redact_next:
            clean.append("<REDACTED>")
            redactions += 1
            redact_next = False
            continue
        if SENSITIVE_OPTION.match(value):
            if "=" in value:
                clean.append(value.split("=", 1)[0] + "=<REDACTED>")
                redactions += 1
            else:
                clean.append(value)
                redact_next = True
            continue
        sanitized, count = redact_text(value, extra_values)
        clean.append(sanitized)
        redactions += count
    return clean, redactions


def sanitize_url(url: str, extra_values: Iterable[str] = ()) -> str:
    if "://" in url:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if parsed.port:
            host += f":{parsed.port}"
        clean = urlunsplit((parsed.scheme, host, parsed.path, parsed.query, ""))
    else:
        clean = url
    return redact_text(clean, extra_values)[0]


class _StreamCapture:
    """Hash a complete byte stream while retaining only a bounded tail in memory."""

    def __init__(self, max_capture_bytes: int) -> None:
        if max_capture_bytes <= 0:
            raise ValueError("max_capture_bytes must be positive")
        self.max_capture_bytes = max_capture_bytes
        self.total_bytes = 0
        self.digest = hashlib.sha256()
        self.tail = bytearray()
        self.error: str | None = None

    def consume(self, stream: Any) -> None:
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                self.total_bytes += len(chunk)
                self.digest.update(chunk)
                if len(chunk) >= self.max_capture_bytes:
                    self.tail = bytearray(chunk[-self.max_capture_bytes :])
                else:
                    self.tail.extend(chunk)
                    overflow = len(self.tail) - self.max_capture_bytes
                    if overflow > 0:
                        del self.tail[:overflow]
        except Exception as exc:  # pragma: no cover - defensive I/O guard
            self.error = str(exc)
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def finalize(self, extra_values: Iterable[str]) -> tuple[list[str], int, str, bool, int]:
        if self.error:
            raise RuntimeError(f"failed to capture subprocess output: {self.error}")
        decoded = bytes(self.tail).decode("utf-8", errors="replace")
        redacted, redactions = redact_text(decoded, extra_values)
        return (
            redacted.splitlines()[-200:],
            self.total_bytes,
            self.digest.hexdigest(),
            self.total_bytes > self.max_capture_bytes,
            redactions,
        )

def terminate_process_tree(proc: subprocess.Popen[Any]) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def run_process(
    argv: list[str],
    cwd: Path,
    timeout_seconds: float,
    *,
    env: dict[str, str] | None = None,
    max_capture_bytes: int = 1024 * 1024,
) -> ProcessResult:
    if not argv or not all(isinstance(value, str) and value for value in argv):
        raise ValueError("argv must be a non-empty string array")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if max_capture_bytes <= 0:
        raise ValueError("max_capture_bytes must be positive")
    cwd = cwd.expanduser().resolve()
    if not cwd.is_dir():
        raise FileNotFoundError(f"working directory does not exist: {cwd}")

    effective_env = os.environ.copy()
    if env:
        effective_env.update(env)
    secrets = sensitive_values_from_env(effective_env)
    sanitized_argv, argv_redactions = sanitize_argv(argv, secrets)
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    start = time.monotonic()
    proc = subprocess.Popen(
        argv,
        cwd=str(cwd),
        env=effective_env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=os.name != "nt",
        creationflags=creationflags,
    )
    assert proc.stdout is not None and proc.stderr is not None
    stdout_capture = _StreamCapture(max_capture_bytes)
    stderr_capture = _StreamCapture(max_capture_bytes)
    stdout_thread = threading.Thread(target=stdout_capture.consume, args=(proc.stdout,), daemon=True)
    stderr_thread = threading.Thread(target=stderr_capture.consume, args=(proc.stderr,), daemon=True)
    stdout_thread.start()
    stderr_thread.start()

    timed_out = False
    try:
        returncode = proc.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        terminate_process_tree(proc)
        try:
            returncode = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            returncode = proc.wait(timeout=5)

    stdout_thread.join(timeout=10)
    stderr_thread.join(timeout=10)
    if stdout_thread.is_alive() or stderr_thread.is_alive():
        terminate_process_tree(proc)
        raise RuntimeError("subprocess output capture did not terminate cleanly")

    stdout_tail, stdout_bytes, stdout_digest, stdout_truncated, stdout_redactions = stdout_capture.finalize(secrets)
    stderr_tail, stderr_bytes, stderr_digest, stderr_truncated, stderr_redactions = stderr_capture.finalize(secrets)
    return ProcessResult(
        argv=sanitized_argv,
        returncode=124 if timed_out else int(returncode),
        timed_out=timed_out,
        duration_seconds=round(time.monotonic() - start, 3),
        stdout_tail=stdout_tail,
        stderr_tail=stderr_tail,
        stdout_bytes=stdout_bytes,
        stderr_bytes=stderr_bytes,
        stdout_sha256=stdout_digest,
        stderr_sha256=stderr_digest,
        stdout_truncated=stdout_truncated,
        stderr_truncated=stderr_truncated,
        redactions=argv_redactions + stdout_redactions + stderr_redactions,
    )

def normalize_relative_path(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("path boundary must be a non-empty string")
    value = value.replace("\\", "/").strip()
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"unsafe relative path: {value}")
    return path.as_posix().rstrip("/")


def paths_overlap(left: str, right: str, *, case_sensitive: bool | None = None) -> bool:
    left_norm = normalize_relative_path(left)
    right_norm = normalize_relative_path(right)
    if case_sensitive is None:
        case_sensitive = os.name != "nt"
    if not case_sensitive:
        left_norm = left_norm.casefold()
        right_norm = right_norm.casefold()
    return (
        left_norm == right_norm
        or left_norm.startswith(right_norm + "/")
        or right_norm.startswith(left_norm + "/")
    )


def is_within_boundary(path: str, boundaries: Iterable[str]) -> bool:
    path_norm = normalize_relative_path(path)
    return any(paths_overlap(path_norm, boundary) and (path_norm == normalize_relative_path(boundary) or path_norm.startswith(normalize_relative_path(boundary) + "/")) for boundary in boundaries)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.lstat().st_mode)


def filesystem_snapshot(root: Path, *, exclude: Iterable[str] = ()) -> dict[str, dict[str, Any]]:
    root = root.resolve()
    excluded = [normalize_relative_path(value) for value in exclude]
    result: dict[str, dict[str, Any]] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if any(rel == item or rel.startswith(item + "/") for item in excluded):
            continue
        if path.is_symlink():
            result[rel] = {"type": "symlink", "target": os.readlink(path), "mode": _mode(path)}
        elif path.is_file():
            result[rel] = {
                "type": "file",
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
                "mode": _mode(path),
            }
        elif path.is_dir():
            result[rel] = {"type": "directory", "mode": _mode(path)}
    return result


def snapshot_diff(before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]]) -> list[str]:
    return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))


def atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)
