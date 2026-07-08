#!/usr/bin/env python3
"""Prepare a bounded Git history rewrite and optionally create a recovery branch."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys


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


def operation_in_progress(repo: Path) -> bool:
    git_dir_text = git(repo, "rev-parse", "--git-dir").stdout.strip()
    git_dir = Path(git_dir_text)
    if not git_dir.is_absolute():
        git_dir = repo / git_dir
    markers = ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"]
    return any((git_dir / marker).exists() for marker in markers)


def safe_slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._/-]+", "-", value).strip("-/")
    return value or "detached"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--execute", action="store_true", help="Create the recovery branch")
    parser.add_argument("--confirm-branch", help="Required on execute; must match current branch")
    parser.add_argument("--recovery-name", help="Optional exact recovery branch name")
    args = parser.parse_args()

    try:
        root = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").stdout.strip()).resolve()
        branch = git(root, "branch", "--show-current").stdout.strip()
        if not branch:
            raise RuntimeError("HEAD is detached; select a branch before preparing a rewrite")
        if operation_in_progress(root):
            raise RuntimeError("Another Git operation is already in progress")
        if git(root, "status", "--porcelain").stdout.strip():
            raise RuntimeError("Worktree or index is not clean")

        old_head = git(root, "rev-parse", "HEAD").stdout.strip()
        base_oid = git(root, "rev-parse", f"{args.base_ref}^{{commit}}").stdout.strip()
        ancestor = git(root, "merge-base", "--is-ancestor", base_oid, old_head, check=False)
        if ancestor.returncode != 0:
            raise RuntimeError(
                "The supplied base ref is not an ancestor of HEAD; refusing to silently widen the rewrite range"
            )
        merge_base = git(root, "merge-base", base_oid, old_head).stdout.strip()
        if merge_base != base_oid:
            raise RuntimeError("The supplied base ref did not resolve to the exact rewrite boundary")
        commits = git(root, "rev-list", "--reverse", f"{base_oid}..{old_head}").stdout.splitlines()
        merges = git(root, "rev-list", "--merges", f"{base_oid}..{old_head}").stdout.splitlines()
        signatures = []
        for line in git(
            root,
            "log",
            "--format=%H%x09%G?",
            f"{base_oid}..{old_head}",
        ).stdout.splitlines():
            commit, status = line.split("\t", 1)
            if status not in {"N", ""}:
                signatures.append({"commit": commit, "signature_status": status})

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        recovery = args.recovery_name or f"recovery/{safe_slug(branch)}-before-rewrite-{timestamp}"
        check_ref = git(root, "check-ref-format", "--branch", recovery, check=False)
        if check_ref.returncode != 0:
            raise RuntimeError(check_ref.stderr.strip() or "Invalid recovery branch name")

        created = False
        if args.execute:
            if args.confirm_branch != branch:
                raise RuntimeError("--confirm-branch must exactly match the current branch")
            if git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{recovery}", check=False).returncode == 0:
                raise RuntimeError("Recovery branch already exists")
            git(root, "branch", recovery, old_head)
            created = True

        result = {
            "schema_version": 1,
            "repository_root": str(root),
            "branch": branch,
            "base_ref": args.base_ref,
            "base_oid": base_oid,
            "merge_base": merge_base,
            "old_head": old_head,
            "old_tree": git(root, "rev-parse", f"{old_head}^{{tree}}").stdout.strip(),
            "commit_count": len(commits),
            "commits": commits,
            "merge_commits": merges,
            "signed_commits": signatures,
            "recovery_ref": f"refs/heads/{recovery}",
            "recovery_created": created,
            "dry_run": not args.execute,
        }
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
