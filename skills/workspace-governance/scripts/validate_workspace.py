#!/usr/bin/env python3
"""Validate a governed workspace and its project record structures."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
from typing import Any

from workspace_common import (
    MANAGED_INDEX_END,
    MANAGED_INDEX_START,
    MANAGED_RECENT_END,
    MANAGED_RECENT_START,
    RECORD_BLOCK_RE,
    RECORD_START_RE,
    REQUIRED_MEMORY_FILES,
    IGNORED_OS_METADATA,
    behavior_like,
    count_records,
    discover_workspace,
    managed_section,
)

INDEX_RE = re.compile(
    r"(?ms)^## Managed Index\s*\n\n"
    r"- Decisions: (?P<decisions>\d+)\n"
    r"- Open todos: (?P<todos>\d+)\n"
    r"- Facts: (?P<facts>\d+)\n"
    r"- Last synchronized: (?P<synced>.+?)\n"
)


def parse_record_ids(text: str) -> tuple[list[str], list[str]]:
    starts = RECORD_START_RE.findall(text)
    complete = [match.group("id") for match in RECORD_BLOCK_RE.finditer(text)]
    return starts, complete


def check_memory(scope_root: Path, max_file_bytes: int) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    directory = scope_root / "MEMORY"
    if not directory.is_dir():
        return {
            "scope": str(scope_root),
            "errors": [f"Missing MEMORY directory: {directory}"],
            "warnings": [],
        }

    entries = sorted(path.name for path in directory.iterdir())
    missing = sorted(set(REQUIRED_MEMORY_FILES) - set(entries))
    ignored_metadata = sorted(set(entries) & IGNORED_OS_METADATA)
    extras = sorted(set(entries) - set(REQUIRED_MEMORY_FILES) - IGNORED_OS_METADATA)
    if missing:
        errors.append(f"Missing memory files: {', '.join(missing)}")
    if extras:
        errors.append(f"MEMORY must contain exactly four content entries; extra entries: {', '.join(extras)}")
    if ignored_metadata:
        warnings.append("Ignored operating-system metadata in MEMORY: " + ", ".join(ignored_metadata))

    contents: dict[str, str] = {}
    for name in REQUIRED_MEMORY_FILES:
        path = directory / name
        if path.is_file():
            if path.stat().st_size > max_file_bytes:
                errors.append(f"{path}: exceeds maximum validated size of {max_file_bytes} bytes")
                continue
            try:
                contents[name] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError as exc:
                errors.append(f"{path}: not valid UTF-8: {exc}")
        elif path.exists():
            errors.append(f"Required memory entry is not a file: {path}")

    summary = contents.get("MEMORY.md")
    if summary is not None:
        for marker in (MANAGED_INDEX_START, MANAGED_INDEX_END, MANAGED_RECENT_START, MANAGED_RECENT_END):
            count = summary.count(marker)
            if count != 1:
                errors.append(f"{directory / 'MEMORY.md'}: marker {marker} occurs {count} times")
        if "## Working Summary" not in summary:
            errors.append(f"{directory / 'MEMORY.md'}: missing Working Summary section")

    all_ids: list[str] = []
    for name in ("决策点.md", "待办.md", "事实.md"):
        text = contents.get(name)
        if text is None:
            continue
        starts, complete = parse_record_ids(text)
        if starts != complete:
            errors.append(
                f"{directory / name}: malformed or unclosed record blocks; starts={starts}, complete={complete}"
            )
        all_ids.extend(complete)
        if behavior_like(text):
            warnings.append(f"Behavior-like rule may be misplaced in {directory / name}")

    duplicates = sorted(record_id for record_id, count in Counter(all_ids).items() if count > 1)
    if duplicates:
        errors.append("Duplicate record IDs across MEMORY files: " + ", ".join(duplicates))

    actual_counts = {
        "decisions": count_records(contents.get("决策点.md", ""), "D-"),
        "todos": count_records(contents.get("待办.md", ""), "T-"),
        "facts": count_records(contents.get("事实.md", ""), "F-"),
    }
    index_counts: dict[str, int] | None = None
    if summary is not None:
        try:
            _, _, index_block = managed_section(summary, MANAGED_INDEX_START, MANAGED_INDEX_END)
        except RuntimeError as exc:
            errors.append(f"{directory / 'MEMORY.md'}: {exc}")
        else:
            match = INDEX_RE.search(index_block)
            if not match:
                errors.append(f"{directory / 'MEMORY.md'}: managed index format is invalid")
            else:
                index_counts = {
                    "decisions": int(match.group("decisions")),
                    "todos": int(match.group("todos")),
                    "facts": int(match.group("facts")),
                }
                if index_counts != actual_counts:
                    errors.append(
                        f"{directory / 'MEMORY.md'}: index counts {index_counts} do not match records {actual_counts}"
                    )

    return {
        "scope": str(scope_root),
        "errors": errors,
        "warnings": warnings,
        "entries": entries,
        "record_ids": all_ids,
        "actual_counts": actual_counts,
        "index_counts": index_counts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Exact workspace root; discovered upward when omitted")
    parser.add_argument("--cwd", default=".")
    parser.add_argument("--max-file-bytes", type=int, default=5_000_000)
    args = parser.parse_args()

    try:
        workspace = (
            Path(args.root).expanduser().resolve()
            if args.root
            else discover_workspace(Path(args.cwd))
        )
        if not workspace.is_dir():
            raise RuntimeError(f"Workspace root is not a directory: {workspace}")

        errors: list[str] = []
        warnings: list[str] = []
        checks: list[dict[str, Any]] = []

        if not (workspace / "AGENTS.md").is_file():
            errors.append("Root AGENTS.md is missing")
        if not (workspace / "Resources").is_dir():
            errors.append("Root Resources directory is missing")
        if not (workspace / "Projects").is_dir():
            errors.append("Root Projects directory is missing")

        root_check = check_memory(workspace, args.max_file_bytes)
        checks.append(root_check)
        errors.extend(root_check["errors"])
        warnings.extend(root_check["warnings"])

        projects_dir = workspace / "Projects"
        if projects_dir.is_dir():
            for project in sorted(
                path for path in projects_dir.iterdir() if path.is_dir() and not path.is_symlink()
            ):
                if not (project / "Resources").is_dir():
                    errors.append(f"Project Resources directory is missing: {project}")
                project_check = check_memory(project, args.max_file_bytes)
                checks.append(project_check)
                errors.extend(project_check["errors"])
                warnings.extend(project_check["warnings"])

        result = {
            "schema_version": 1,
            "ok": not errors,
            "workspace_root": str(workspace),
            "errors": errors,
            "warnings": warnings,
            "memory_checks": checks,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if not errors else 3
    except Exception as exc:
        print(
            json.dumps(
                {"schema_version": 1, "ok": False, "error": str(exc)},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
