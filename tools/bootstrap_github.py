#!/usr/bin/env python3
"""Plan or explicitly create the initial GitHub repository and push the current branch."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--repo", required=True, help="Exact owner/name")
    parser.add_argument("--visibility", choices=["private", "public", "internal"], default="private")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-repo")
    args = parser.parse_args()
    try:
        root = Path(args.root).resolve()
        if "/" not in args.repo or args.repo.startswith("/") or args.repo.endswith("/"):
            raise ValueError("--repo must be an exact owner/name")
        if git(root, "rev-parse", "--show-toplevel").returncode != 0:
            raise ValueError("root is not a Git repository")
        branch = git(root, "branch", "--show-current").stdout.strip()
        if not branch:
            raise ValueError("HEAD is detached")
        status = git(root, "status", "--porcelain").stdout.strip()
        if status:
            raise ValueError("worktree must be clean before the initial remote push")
        if git(root, "remote", "get-url", "origin").returncode == 0:
            raise ValueError("origin already exists; use the guarded Git workflow instead")
        command = ["gh", "repo", "create", args.repo, f"--{args.visibility}", "--source", str(root), "--remote", "origin", "--push"]
        result = {
            "schema_version": 1,
            "root": str(root),
            "repository": args.repo,
            "visibility": args.visibility,
            "branch": branch,
            "command": command,
            "dry_run": not args.execute,
            "remote_write_performed": False,
        }
        if args.execute:
            if args.confirm_repo != args.repo:
                raise ValueError("--confirm-repo must exactly match --repo")
            if not shutil.which("gh"):
                raise RuntimeError("gh is required")
            proc = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.strip() or "gh repo create failed")
            result["dry_run"] = False
            result["remote_write_performed"] = True
            result["origin"] = git(root, "remote", "get-url", "origin").stdout.strip()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
