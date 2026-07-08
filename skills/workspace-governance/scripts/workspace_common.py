#!/usr/bin/env python3
"""Shared helpers for governed workspace scripts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable

REQUIRED_MEMORY_FILES = ("MEMORY.md", "决策点.md", "待办.md", "事实.md")
IGNORED_OS_METADATA = {".DS_Store", "Thumbs.db", "desktop.ini"}
MANAGED_INDEX_START = "<!-- managed:index:start -->"
MANAGED_INDEX_END = "<!-- managed:index:end -->"
MANAGED_RECENT_START = "<!-- managed:recent:start -->"
MANAGED_RECENT_END = "<!-- managed:recent:end -->"
RECORD_START_RE = re.compile(r"^<!-- record:([A-Z]-[A-Za-z0-9._-]+) -->$", re.MULTILINE)
RECORD_BLOCK_RE = re.compile(
    r"(?ms)^<!-- record:(?P<id>[A-Z]-[A-Za-z0-9._-]+) -->\n.*?^<!-- /record:(?P=id) -->\n?"
)
BEHAVIOR_HINT_RE = re.compile(
    r"(?im)^\s*(?:always|never|must|must not|do not|禁止|必须|永远|不要|不得)\b"
)
RESERVED_MARKER_RE = re.compile(r"<!--\s*(?:/?record:|managed:)", re.IGNORECASE)
SENSITIVE_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:sk|rk)-[A-Za-z0-9_-]{20,}\b"),
)
WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


@dataclass(frozen=True)
class FileSnapshot:
    path: Path
    exists: bool
    sha256: str | None
    content: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def discover_workspace(start: Path) -> Path:
    start = start.expanduser().resolve()
    candidates = [start, *start.parents]
    for candidate in candidates:
        if (
            (candidate / "AGENTS.md").is_file()
            and (candidate / "MEMORY").is_dir()
            and (candidate / "Resources").is_dir()
            and (candidate / "Projects").is_dir()
        ):
            return candidate
    raise RuntimeError("No governed workspace found from the supplied path upward")


def discover_project(workspace: Path, cwd: Path) -> Path | None:
    workspace = workspace.resolve()
    projects = (workspace / "Projects").resolve()
    try:
        rel = cwd.resolve().relative_to(projects)
    except ValueError:
        return None
    if not rel.parts:
        return None
    project = projects / rel.parts[0]
    return project if project.is_dir() else None


def validate_project_name(name: str) -> str:
    if not name or not name.strip():
        raise ValueError("Project name must not be empty")
    if name != name.strip():
        raise ValueError("Project name must not start or end with whitespace")
    if name.endswith("."):
        raise ValueError("Project name must not end with a period")
    if any(ord(ch) < 32 for ch in name):
        raise ValueError("Project name contains control characters")
    if "/" in name or "\\" in name:
        raise ValueError("Project name must be one directory name, not a path")
    if name in {".", ".."}:
        raise ValueError("Project name is not valid")
    stem = name.split(".", 1)[0].upper()
    if stem in WINDOWS_RESERVED:
        raise ValueError("Project name is reserved on Windows")
    return name


def memory_dir(scope_root: Path) -> Path:
    directory = scope_root.resolve() / "MEMORY"
    if not directory.is_dir():
        raise RuntimeError(f"MEMORY directory does not exist: {directory}")
    return directory


def snapshot(path: Path) -> FileSnapshot:
    if not path.exists():
        return FileSnapshot(path=path, exists=False, sha256=None, content="")
    content = path.read_text(encoding="utf-8")
    return FileSnapshot(path=path, exists=True, sha256=sha256_bytes(content.encode("utf-8")), content=content)


def atomic_replace_many(changes: dict[Path, str], expected: dict[Path, FileSnapshot]) -> None:
    """Optimistic, best-effort atomic multi-file replacement with rollback."""
    for path, snap in expected.items():
        current = snapshot(path)
        if current.exists != snap.exists or current.sha256 != snap.sha256:
            raise RuntimeError(f"File changed concurrently: {path}")

    temp_paths: dict[Path, Path] = {}
    old_bytes: dict[Path, bytes | None] = {}
    replaced: list[Path] = []
    try:
        for path, content in changes.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            old_bytes[path] = path.read_bytes() if path.exists() else None
            fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.stage.", dir=str(path.parent))
            temp = Path(temp_name)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            temp_paths[path] = temp

        for path, temp in temp_paths.items():
            os.replace(temp, path)
            replaced.append(path)

    except Exception:
        for path in reversed(replaced):
            old = old_bytes[path]
            if old is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(old)
        raise
    finally:
        for temp in temp_paths.values():
            temp.unlink(missing_ok=True)


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read JSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"JSON root must be an object: {path}")
    return data


def asset_root() -> Path:
    return Path(__file__).resolve().parents[1] / "assets"


def copy_plan(template_root: Path, destination_root: Path) -> list[tuple[Path, Path]]:
    files = [path for path in template_root.rglob("*") if path.is_file()]
    return [(path, destination_root / path.relative_to(template_root)) for path in sorted(files)]


def count_records(text: str, prefix: str) -> int:
    return sum(1 for record_id in RECORD_START_RE.findall(text) if record_id.startswith(prefix))


def managed_section(text: str, start: str, end: str) -> tuple[int, int, str]:
    first = text.find(start)
    last = text.find(end)
    if first == -1 or last == -1 or last < first:
        raise RuntimeError(f"Managed markers are missing or malformed: {start} / {end}")
    if text.find(start, first + 1) != -1 or text.find(end, last + 1) != -1:
        raise RuntimeError(f"Managed markers occur more than once: {start} / {end}")
    end_pos = last + len(end)
    return first, end_pos, text[first:end_pos]


def replace_managed_section(text: str, start: str, end: str, replacement: str) -> str:
    first, end_pos, _ = managed_section(text, start, end)
    return text[:first] + replacement.rstrip() + "\n" + text[end_pos:].lstrip("\n")


def record_events_from_summary(summary_text: str) -> list[str]:
    _, _, block = managed_section(summary_text, MANAGED_RECENT_START, MANAGED_RECENT_END)
    lines = block.splitlines()
    events = [line for line in lines if line.startswith("- ")]
    return [] if events == ["- No record events yet."] else events


def build_index(decisions: int, todos: int, facts: int, timestamp: str) -> str:
    return (
        f"{MANAGED_INDEX_START}\n"
        "## Managed Index\n\n"
        f"- Decisions: {decisions}\n"
        f"- Open todos: {todos}\n"
        f"- Facts: {facts}\n"
        f"- Last synchronized: {timestamp}\n"
        f"{MANAGED_INDEX_END}"
    )


def build_recent(events: Iterable[str]) -> str:
    normalized = list(events)[-10:]
    body = "\n".join(normalized) if normalized else "No record events yet."
    return (
        f"{MANAGED_RECENT_START}\n"
        "## Recent Record Events\n\n"
        f"{body}\n"
        f"{MANAGED_RECENT_END}"
    )


def contains_sensitive_material(text: str) -> bool:
    return any(pattern.search(text) for pattern in SENSITIVE_PATTERNS)


def contains_reserved_marker(text: str) -> bool:
    return bool(RESERVED_MARKER_RE.search(text))


def behavior_like(text: str) -> bool:
    return bool(BEHAVIOR_HINT_RE.search(text))


def safe_record_id(prefix: str, seed: str, explicit: str | None = None) -> str:
    if explicit:
        if not re.fullmatch(rf"{re.escape(prefix)}-[A-Za-z0-9._-]+", explicit):
            raise ValueError(f"Record ID must match {prefix}-[A-Za-z0-9._-]+")
        return explicit
    suffix = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{suffix}"
