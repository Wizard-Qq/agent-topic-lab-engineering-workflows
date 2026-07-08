#!/usr/bin/env python3
"""Inspect governed workspace context without modifying files."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

from workspace_common import (
    REQUIRED_MEMORY_FILES,
    IGNORED_OS_METADATA,
    behavior_like,
    discover_project,
    discover_workspace,
    sha256_file,
)


def inspect_memory(
    scope_root: Path,
    include_content: bool,
    remaining: list[int],
    max_file_bytes: int,
) -> dict[str, Any]:
    directory = scope_root / "MEMORY"
    files: dict[str, Any] = {}
    warnings: list[str] = []
    if not directory.is_dir():
        return {
            "root": str(scope_root),
            "memory_directory": str(directory),
            "missing": list(REQUIRED_MEMORY_FILES),
            "extra_entries": [],
            "files": {},
            "warnings": [f"MEMORY directory is missing: {directory}"],
        }

    entries = sorted(path.name for path in directory.iterdir())
    ignored_metadata = sorted(set(entries) & IGNORED_OS_METADATA)
    extras = sorted(set(entries) - set(REQUIRED_MEMORY_FILES) - IGNORED_OS_METADATA)
    missing = [name for name in REQUIRED_MEMORY_FILES if not (directory / name).is_file()]

    for name in REQUIRED_MEMORY_FILES:
        path = directory / name
        if not path.is_file():
            files[name] = {"exists": False}
            continue
        size = path.stat().st_size
        item: dict[str, Any] = {
            "exists": True,
            "path": str(path),
            "size_bytes": size,
        }
        content: str | None = None
        if size <= max_file_bytes:
            item["sha256"] = sha256_file(path)
            content = path.read_text(encoding="utf-8")
        else:
            item["sha256_omitted"] = "file exceeds per-file scan limit"
            warnings.append(f"Memory file exceeds scan limit and was not content-scanned or hashed: {path}")

        if include_content:
            if content is None:
                item["content_omitted"] = "file exceeds per-file content limit"
            elif size <= remaining[0]:
                item["content"] = content
                remaining[0] -= size
            else:
                item["content_omitted"] = "aggregate content limit reached"

        if name != "MEMORY.md" and content is not None and behavior_like(content):
            warnings.append(f"Behavior-like language detected in {path}; verify placement in AGENTS.md")
        files[name] = item

    return {
        "root": str(scope_root),
        "memory_directory": str(directory),
        "missing": missing,
        "extra_entries": extras,
        "ignored_os_metadata": ignored_metadata,
        "files": files,
        "warnings": warnings,
    }


def list_resources(directory: Path, limit: int) -> dict[str, Any]:
    if not directory.is_dir():
        return {"exists": False, "files": [], "truncated": False}
    items: list[dict[str, Any]] = []
    truncated = False
    if limit <= 0:
        return {"exists": True, "files": [], "files_listed": 0, "truncated": any(directory.iterdir())}

    for current_root, dir_names, file_names in os.walk(directory, topdown=True, followlinks=False):
        dir_names[:] = sorted(
            name for name in dir_names if not (Path(current_root) / name).is_symlink()
        )
        for name in sorted(file_names):
            path = Path(current_root) / name
            if path.is_symlink() or not path.is_file():
                continue
            if len(items) >= limit:
                truncated = True
                break
            items.append(
                {
                    "path": path.relative_to(directory).as_posix(),
                    "size_bytes": path.stat().st_size,
                }
            )
        if truncated:
            break
    return {
        "exists": True,
        "files": items,
        "files_listed": len(items),
        "truncated": truncated,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="Workspace root; discovered upward from --cwd when omitted")
    parser.add_argument("--cwd", default=".", help="Current task directory")
    parser.add_argument("--include-content", action="store_true", help="Include MEMORY file content in JSON")
    parser.add_argument("--max-content-bytes", type=int, default=512_000)
    parser.add_argument("--max-file-bytes", type=int, default=2_000_000)
    parser.add_argument("--resource-limit", type=int, default=200)
    args = parser.parse_args()

    try:
        cwd = Path(args.cwd).expanduser().resolve()
        if args.root:
            workspace = Path(args.root).expanduser().resolve()
            if not workspace.is_dir():
                raise RuntimeError(f"Workspace root is not a directory: {workspace}")
        else:
            workspace = discover_workspace(cwd)

        project = discover_project(workspace, cwd) if (workspace / "Projects").is_dir() else None
        remaining = [max(0, args.max_content_bytes)]
        root_memory = inspect_memory(workspace, args.include_content, remaining, args.max_file_bytes)
        project_memory = (
            inspect_memory(project, args.include_content, remaining, args.max_file_bytes) if project else None
        )

        errors: list[str] = []
        warnings = [*root_memory["warnings"]]
        if project_memory:
            warnings.extend(project_memory["warnings"])

        root_agents = workspace / "AGENTS.md"
        if not root_agents.is_file():
            errors.append(f"Root AGENTS.md is missing: {root_agents}")
        if not (workspace / "Resources").is_dir():
            errors.append(f"Root Resources directory is missing: {workspace / 'Resources'}")
        if not (workspace / "Projects").is_dir():
            errors.append(f"Root Projects directory is missing: {workspace / 'Projects'}")
        if root_memory["missing"]:
            errors.append("Root MEMORY files are missing: " + ", ".join(root_memory["missing"]))
        if project_memory and project_memory["missing"]:
            errors.append("Project MEMORY files are missing: " + ", ".join(project_memory["missing"]))

        result = {
            "schema_version": 1,
            "ok": not errors,
            "workspace_root": str(workspace),
            "cwd": str(cwd),
            "active_project": str(project) if project else None,
            "root_agents": (
                {"path": str(root_agents), "sha256": sha256_file(root_agents)}
                if root_agents.is_file()
                else {"path": str(root_agents), "exists": False}
            ),
            "project_agents": (
                {
                    "path": str(project / "AGENTS.md"),
                    "sha256": sha256_file(project / "AGENTS.md"),
                }
                if project and (project / "AGENTS.md").is_file()
                else None
            ),
            "memory_read_order": [
                str(workspace / "MEMORY"),
                *([str(project / "MEMORY")] if project else []),
            ],
            "root_memory": root_memory,
            "project_memory": project_memory,
            "resources": {
                "root": list_resources(workspace / "Resources", max(0, args.resource_limit)),
                "project": (
                    list_resources(project / "Resources", max(0, args.resource_limit)) if project else None
                ),
            },
            "errors": errors,
            "warnings": warnings,
            "content_bytes_remaining": remaining[0],
            "writes_performed": False,
            "network_read_performed": False,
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
