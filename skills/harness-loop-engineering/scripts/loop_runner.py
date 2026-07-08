#!/usr/bin/env python3
"""Run a bounded verification/repair loop with isolated adapter execution and scoped application."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time
import uuid
from typing import Any, Iterable

from harness_common import atomic_json, fingerprint, load_toml, project_root, run_process
from runtime_security import (
    filesystem_snapshot,
    is_within_boundary,
    normalize_relative_path,
    snapshot_diff,
    sanitize_argv,
    sensitive_values_from_env,
)

DEFAULT_EXCLUDES = [
    ".git",
    ".harness/episodes",
    ".envs",
    ".venv",
    "provenance/runs",
    "provenance/reports",
    "results",
    "dist",
    "work",
    ".nextflow",
    "R/renv/library",
]


def append_event(path: Path, data: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, ensure_ascii=False) + "\n")


def _excluded(rel: str, excludes: list[str]) -> bool:
    return any(rel == item or rel.startswith(item + "/") for item in excludes)


def copy_project(root: Path, destination: Path, excludes: list[str], max_bytes: int, max_files: int) -> tuple[int, int]:
    total = 0
    entries = 0
    for source in sorted(root.rglob("*")):
        rel = source.relative_to(root).as_posix()
        if _excluded(rel, excludes):
            continue
        entries += 1
        if entries > max_files:
            raise RuntimeError(
                f"repair sandbox copy exceeds {max_files} entries; use a narrower project or an external container sandbox"
            )
        target = destination / rel
        if source.is_symlink():
            target.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.readlink(source), target)
        elif source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            try:
                target.chmod(stat.S_IMODE(source.stat().st_mode))
            except OSError:
                pass
        elif source.is_file():
            total += source.stat().st_size
            if total > max_bytes:
                raise RuntimeError(
                    f"repair sandbox copy exceeds {max_bytes} bytes; use a narrower project or an external container sandbox"
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target, follow_symlinks=False)
    return total, entries


def apply_changed_path(sandbox: Path, root: Path, relative: str) -> None:
    source = sandbox / relative
    target = root / relative
    if not source.exists() and not source.is_symlink():
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        return
    if source.is_symlink():
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        os.symlink(os.readlink(source), target)
        return
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".harness-tmp")
    shutil.copy2(source, temporary, follow_symlinks=False)
    temporary.replace(target)


def validate_commands(commands: Any) -> list[list[str]]:
    if not isinstance(commands, list) or not commands:
        raise ValueError("At least one deterministic verification command is required")
    validated: list[list[str]] = []
    for command in commands:
        if not isinstance(command, list) or not command or not all(isinstance(item, str) and item for item in command):
            raise ValueError("verification commands must be non-empty string arrays")
        validated.append(command)
    return validated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--adapter-json", help="JSON string array for one repair adapter invocation")
    parser.add_argument("--allow-write-path", action="append", default=[])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args()
    try:
        root = project_root(Path(args.project))
        inner = load_toml(root / ".harness" / "loop.toml").get("inner_loop", {})
        commands = validate_commands(inner.get("verify", []))
        budgets = {
            key: int(inner.get(key, default))
            for key, default in (
                ("max_iterations", 3),
                ("max_seconds", 900),
                ("command_timeout_seconds", 300),
                ("repeated_failure_limit", 2),
                ("max_capture_bytes", 1024 * 1024),
                ("sandbox_max_bytes", 128 * 1024 * 1024),
                ("sandbox_max_files", 100000),
            )
        }
        if any(value <= 0 for value in budgets.values()):
            raise ValueError("all loop budgets must be positive")
        adapter = json.loads(args.adapter_json) if args.adapter_json else []
        if adapter and (not isinstance(adapter, list) or not adapter or not all(isinstance(value, str) and value for value in adapter)):
            raise ValueError("adapter must be a non-empty JSON string array")
        boundaries = [normalize_relative_path(path) for path in args.allow_write_path]
        if adapter and not boundaries:
            raise ValueError("repair adapters require explicit --allow-write-path boundaries")
        excludes = [normalize_relative_path(value) for value in inner.get("sandbox_exclude_paths", DEFAULT_EXCLUDES)]
        for boundary in boundaries:
            excludes = [value for value in excludes if not (value == boundary or value.startswith(boundary + "/") or boundary.startswith(value + "/"))]

        secret_values = sensitive_values_from_env()
        plan = {
            "schema_version": 2,
            "project_root": str(root),
            "commands": [sanitize_argv(command, secret_values)[0] for command in commands],
            "repair_adapter": sanitize_argv(adapter, secret_values)[0] if adapter else [],
            "allowed_write_paths": boundaries,
            "sandbox_exclude_paths": excludes,
            "budgets": budgets,
            "dry_run": not args.execute,
        }
        if not args.execute:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 0
        if args.confirm_project != str(root):
            raise ValueError("Exact project confirmation required")

        episode_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        episode_dir = root / ".harness" / "episodes" / episode_id
        episode_dir.mkdir(parents=True, exist_ok=False)
        events_path = episode_dir / "events.jsonl"
        started = time.monotonic()
        failure_counts: dict[str, int] = {}
        iterations: list[dict[str, Any]] = []
        status = "budget_exhausted"

        for iteration in range(1, budgets["max_iterations"] + 1):
            if time.monotonic() - started >= budgets["max_seconds"]:
                status = "timeout"
                break
            checks: list[dict[str, Any]] = []
            failure: dict[str, Any] | None = None
            for argv in commands:
                result = run_process(
                    argv,
                    root,
                    budgets["command_timeout_seconds"],
                    max_capture_bytes=budgets["max_capture_bytes"],
                ).to_dict()
                result["fingerprint"] = (
                    fingerprint(result["returncode"], "\n".join(result["stderr_tail"]), "\n".join(result["stdout_tail"]))
                    if result["returncode"]
                    else None
                )
                checks.append(result)
                append_event(events_path, {"type": "verification", "iteration": iteration, **result})
                if result["returncode"]:
                    failure = result
                    break
            iterations.append({"iteration": iteration, "checks": checks})
            if not failure:
                status = "passed"
                break

            fp = str(failure["fingerprint"])
            failure_counts[fp] = failure_counts.get(fp, 0) + 1
            if failure_counts[fp] >= budgets["repeated_failure_limit"]:
                status = "repeated_failure"
                break
            if not adapter:
                status = "repair_required"
                break

            root_before = filesystem_snapshot(root, exclude=excludes)
            with tempfile.TemporaryDirectory(prefix="harness-repair-") as temporary:
                sandbox = Path(temporary) / "project"
                sandbox.mkdir()
                copied_bytes, copied_entries = copy_project(
                    root,
                    sandbox,
                    excludes,
                    budgets["sandbox_max_bytes"],
                    budgets["sandbox_max_files"],
                )
                sandbox_before = filesystem_snapshot(sandbox, exclude=[])
                payload = Path(temporary) / "adapter-payload.json"
                atomic_json(
                    payload,
                    {
                        "schema_version": 2,
                        "failure": failure,
                        "allowed_write_paths": boundaries,
                        "sandbox_project": str(sandbox),
                    },
                )
                adapter_result = run_process(
                    [*adapter, str(payload)],
                    sandbox,
                    budgets["command_timeout_seconds"],
                    max_capture_bytes=budgets["max_capture_bytes"],
                ).to_dict()
                sandbox_after = filesystem_snapshot(sandbox, exclude=[])
                changed_paths = snapshot_diff(sandbox_before, sandbox_after)
                out_of_scope = [path for path in changed_paths if not is_within_boundary(path, boundaries)]
                root_now = filesystem_snapshot(root, exclude=excludes)
                concurrent_changes = snapshot_diff(root_before, root_now)
                event = {
                    "type": "repair_adapter",
                    "iteration": iteration,
                    "copied_bytes": copied_bytes,
                    "copied_entries": copied_entries,
                    "result": adapter_result,
                    "changed_paths": changed_paths,
                    "out_of_scope": out_of_scope,
                    "concurrent_changes": concurrent_changes,
                }
                append_event(events_path, event)
                if adapter_result["returncode"]:
                    status = "adapter_failed"
                    break
                if out_of_scope:
                    status = "write_boundary_violation"
                    break
                if concurrent_changes:
                    status = "concurrent_project_change"
                    break
                for relative in changed_paths:
                    apply_changed_path(sandbox, root, relative)

        result = {
            **plan,
            "dry_run": False,
            "episode_id": episode_id,
            "status": status,
            "duration_seconds": round(time.monotonic() - started, 3),
            "iterations": iterations,
            "failure_counts": failure_counts,
        }
        atomic_json(episode_dir / "episode.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if status == "passed" else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "status": "error", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
