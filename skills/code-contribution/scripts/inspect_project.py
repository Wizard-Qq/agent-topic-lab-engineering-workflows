#!/usr/bin/env python3
"""Inspect Agent Topic Lab project context without modifying the repository."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any


LOCKFILES = {
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "bun.lock": "bun",
    "bun.lockb": "bun",
}


def run_git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover_instruction_chain(root: Path, cwd: Path, fallbacks: list[str]) -> list[dict[str, Any]]:
    try:
        rel = cwd.resolve().relative_to(root.resolve())
    except ValueError:
        cwd = root
        rel = Path(".")

    directories = [root]
    current = root
    for part in rel.parts:
        if part == ".":
            continue
        current = current / part
        directories.append(current)

    chain: list[dict[str, Any]] = []
    names = ["AGENTS.override.md", "AGENTS.md", *fallbacks]
    for directory in directories:
        selected: Path | None = None
        for name in names:
            candidate = directory / name
            if candidate.is_file() and candidate.stat().st_size > 0:
                selected = candidate
                break
        if selected:
            chain.append(
                {
                    "path": str(selected),
                    "relative_path": selected.relative_to(root).as_posix(),
                    "size_bytes": selected.stat().st_size,
                    "sha256": sha256_file(selected),
                }
            )
    return chain


def parse_package_manager(frontend: Path, workflow_files: list[Path]) -> dict[str, Any]:
    package_json = frontend / "package.json"
    declared: str | None = None
    declared_raw: str | None = None
    scripts: dict[str, str] = {}
    errors: list[str] = []

    if package_json.is_file():
        try:
            data = json.loads(package_json.read_text(encoding="utf-8"))
            declared_raw = data.get("packageManager")
            if isinstance(declared_raw, str) and declared_raw:
                declared = declared_raw.split("@", 1)[0].lower()
            raw_scripts = data.get("scripts", {})
            if isinstance(raw_scripts, dict):
                scripts = {str(k): str(v) for k, v in raw_scripts.items()}
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Cannot parse frontend/package.json: {exc}")

    lockfiles = [name for name in LOCKFILES if (frontend / name).exists()]
    lock_managers = sorted({LOCKFILES[name] for name in lockfiles})

    ci_hints: set[str] = set()
    for workflow in workflow_files:
        try:
            text = workflow.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        for manager in ("npm", "pnpm", "yarn", "bun"):
            if manager in text:
                ci_hints.add(manager)

    status = "unknown"
    selected: str | None = None
    if declared:
        incompatible = [manager for manager in lock_managers if manager != declared]
        if incompatible:
            status = "conflict"
            errors.append(
                f"packageManager declares {declared}, but lockfiles indicate {', '.join(incompatible)}"
            )
        else:
            status = "selected"
            selected = declared
    elif len(lock_managers) == 1:
        status = "selected"
        selected = lock_managers[0]
    elif len(lock_managers) > 1:
        status = "ambiguous"
        errors.append(f"Multiple package managers inferred from lockfiles: {', '.join(lock_managers)}")

    return {
        "status": status,
        "selected": selected,
        "declared": declared_raw,
        "lockfiles": lockfiles,
        "lockfile_managers": lock_managers,
        "ci_hints": sorted(ci_hints),
        "scripts": scripts,
        "errors": errors,
    }


def parse_gitmodules(root: Path) -> list[dict[str, str]]:
    path = root / ".gitmodules"
    if not path.is_file():
        return []
    proc = subprocess.run(
        ["git", "config", "-f", str(path), "--get-regexp", r"^submodule\..*\.(path|url|branch)$"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stderr.strip() or "Cannot parse .gitmodules")

    entries: dict[str, dict[str, str]] = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        key, value = line.split(None, 1)
        parts = key.split(".")
        if len(parts) < 3:
            continue
        name = ".".join(parts[1:-1])
        field = parts[-1]
        entries.setdefault(name, {"name": name})[field] = value.strip()
    return sorted(entries.values(), key=lambda item: item.get("name", ""))


def git_operation_state(root: Path) -> list[str]:
    git_dir_proc = run_git(root, "rev-parse", "--git-dir")
    git_dir = Path(git_dir_proc.stdout.strip())
    if not git_dir.is_absolute():
        git_dir = root / git_dir

    markers = {
        "MERGE_HEAD": "merge",
        "CHERRY_PICK_HEAD": "cherry-pick",
        "REVERT_HEAD": "revert",
        "BISECT_LOG": "bisect",
    }
    active = [name for marker, name in markers.items() if (git_dir / marker).exists()]
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        active.append("rebase")
    return sorted(active)


def inspect(repo: Path, cwd: Path, fallbacks: list[str]) -> dict[str, Any]:
    root_proc = run_git(repo, "rev-parse", "--show-toplevel")
    root = Path(root_proc.stdout.strip()).resolve()
    cwd = cwd.resolve()

    workflows_dir = root / ".github" / "workflows"
    workflow_files = (
        sorted(
            [
                path
                for path in workflows_dir.iterdir()
                if path.is_file() and path.suffix.lower() in {".yml", ".yaml"}
            ]
        )
        if workflows_dir.is_dir()
        else []
    )

    submodules = parse_gitmodules(root)
    backend_entry = next((item for item in submodules if item.get("path") == "backend"), None)

    backend_index = run_git(root, "ls-files", "--stage", "--", "backend", check=False)
    backend_gitlink = False
    backend_gitlink_oid: str | None = None
    if backend_index.returncode == 0 and backend_index.stdout.strip():
        first = backend_index.stdout.splitlines()[0].split()
        if len(first) >= 2 and first[0] == "160000":
            backend_gitlink = True
            backend_gitlink_oid = first[1]

    required_markers = {
        "frontend_package_json": (root / "frontend" / "package.json").is_file(),
        "gitmodules_file": (root / ".gitmodules").is_file(),
        "backend_submodule_entry": backend_entry is not None,
        "backend_gitlink_in_index": backend_gitlink,
    }
    informational_markers = {
        "backend_worktree_present": (root / "backend").is_dir(),
        "backend_git_directory_present": (root / "backend" / ".git").exists(),
    }
    verified = all(required_markers.values())

    status = run_git(root, "status", "--porcelain=v2", "--branch").stdout.splitlines()
    branch = run_git(root, "branch", "--show-current").stdout.strip() or None
    head = run_git(root, "rev-parse", "HEAD").stdout.strip()
    shallow = run_git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    submodule_status = run_git(root, "submodule", "status", "--recursive", check=False)

    package_manager = parse_package_manager(root / "frontend", workflow_files)
    instruction_chain = discover_instruction_chain(root, cwd, fallbacks)

    return {
        "schema_version": 1,
        "repository": {
            "root": str(root),
            "cwd": str(cwd),
            "branch": branch,
            "head": head,
            "shallow": shallow,
            "operation_in_progress": git_operation_state(root),
            "status_porcelain_v2": status,
        },
        "project_identity": {
            "verified": verified,
            "required_markers": required_markers,
            "informational_markers": informational_markers,
            "submodules": submodules,
            "backend_submodule": backend_entry,
            "backend_gitlink_oid": backend_gitlink_oid,
        },
        "instructions": {
            "project_chain": instruction_chain,
            "fallback_names": fallbacks,
            "note": "Codex may already have loaded global and project instructions; this is project-local audit evidence.",
        },
        "frontend": {
            "package_manager": package_manager,
        },
        "ci": {
            "workflow_files": [path.relative_to(root).as_posix() for path in workflow_files],
        },
        "backend": {
            "submodule_status_exit_code": submodule_status.returncode,
            "submodule_status": submodule_status.stdout.splitlines(),
            "submodule_status_error": submodule_status.stderr.strip() or None,
        },
        "network_read_performed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Path inside the Git repository")
    parser.add_argument("--cwd", default=".", help="Working directory used for instruction-chain discovery")
    parser.add_argument(
        "--fallback",
        action="append",
        default=[],
        help="Additional project instruction fallback filename; may be repeated",
    )
    args = parser.parse_args()

    try:
        result = inspect(Path(args.repo), Path(args.cwd), args.fallback)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["project_identity"]["verified"] else 3
    except Exception as exc:
        print(
            json.dumps(
                {"schema_version": 1, "ok": False, "error": str(exc), "network_read_performed": False},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
