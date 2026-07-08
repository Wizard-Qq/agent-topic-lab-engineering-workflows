#!/usr/bin/env python3
"""Inspect local Git state and effective project instructions without writes or network access."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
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


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def instruction_chain(root: Path, cwd: Path, fallbacks: list[str]) -> list[dict[str, Any]]:
    try:
        rel = cwd.resolve().relative_to(root.resolve())
    except ValueError:
        cwd = root
        rel = Path(".")
    dirs = [root]
    current = root
    for part in rel.parts:
        if part == ".":
            continue
        current = current / part
        dirs.append(current)

    result = []
    for directory in dirs:
        for name in ["AGENTS.override.md", "AGENTS.md", *fallbacks]:
            candidate = directory / name
            if candidate.is_file() and candidate.stat().st_size:
                result.append(
                    {
                        "path": str(candidate),
                        "relative_path": candidate.relative_to(root).as_posix(),
                        "size_bytes": candidate.stat().st_size,
                        "sha256": digest(candidate),
                    }
                )
                break
    return result


def operation_state(root: Path) -> list[str]:
    git_dir_text = git(root, "rev-parse", "--git-dir").stdout.strip()
    git_dir = Path(git_dir_text)
    if not git_dir.is_absolute():
        git_dir = root / git_dir
    states = []
    for marker, name in {
        "MERGE_HEAD": "merge",
        "CHERRY_PICK_HEAD": "cherry-pick",
        "REVERT_HEAD": "revert",
        "BISECT_LOG": "bisect",
    }.items():
        if (git_dir / marker).exists():
            states.append(name)
    if (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists():
        states.append("rebase")
    return sorted(states)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--cwd", default=".")
    parser.add_argument("--fallback", action="append", default=[])
    parser.add_argument("--log-count", type=int, default=20)
    args = parser.parse_args()

    try:
        root = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").stdout.strip()).resolve()
        branch = git(root, "branch", "--show-current").stdout.strip() or None
        result = {
            "schema_version": 1,
            "repository_root": str(root),
            "cwd": str(Path(args.cwd).resolve()),
            "branch": branch,
            "detached_head": branch is None,
            "head": git(root, "rev-parse", "HEAD").stdout.strip(),
            "shallow": git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true",
            "operation_in_progress": operation_state(root),
            "status_porcelain_v2": git(root, "status", "--porcelain=v2", "--branch").stdout.splitlines(),
            "staged_paths": git(root, "diff", "--cached", "--name-only").stdout.splitlines(),
            "unstaged_paths": git(root, "diff", "--name-only").stdout.splitlines(),
            "untracked_paths": git(root, "ls-files", "--others", "--exclude-standard").stdout.splitlines(),
            "remotes": git(root, "remote", "-v").stdout.splitlines(),
            "local_branches": git(
                root,
                "for-each-ref",
                "--format=%(refname:short)%09%(objectname)%09%(upstream:short)",
                "refs/heads",
            ).stdout.splitlines(),
            "recent_history": git(
                root,
                "log",
                "--graph",
                "--oneline",
                "--decorate",
                "--all",
                f"-n{max(1, args.log_count)}",
            ).stdout.splitlines(),
            "instructions": instruction_chain(root, Path(args.cwd), args.fallback),
            "network_read_performed": False,
            "writes_performed": False,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
