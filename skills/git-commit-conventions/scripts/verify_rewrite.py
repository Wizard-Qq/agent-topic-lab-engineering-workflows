#!/usr/bin/env python3
"""Verify that a linear metadata-only Git rewrite preserved patch content."""

from __future__ import annotations

import argparse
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


def commit_list(repo: Path, base: str, head: str) -> list[str]:
    return git(repo, "rev-list", "--reverse", f"{base}..{head}").stdout.splitlines()


def patch_id(repo: Path, commit: str) -> str:
    show = subprocess.Popen(
        ["git", "-C", str(repo), "show", "--pretty=format:", "--binary", commit],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    patch = subprocess.run(
        ["git", "patch-id", "--stable"],
        stdin=show.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert show.stdout is not None
    show.stdout.close()
    show_stderr = show.stderr.read().decode("utf-8", errors="replace") if show.stderr else ""
    show_rc = show.wait()
    if show_rc != 0:
        raise RuntimeError(show_stderr.strip() or f"Cannot show commit {commit}")
    if patch.returncode != 0:
        raise RuntimeError(patch.stderr.decode("utf-8", errors="replace").strip() or "patch-id failed")
    output = patch.stdout.decode("utf-8", errors="replace").strip()
    return output.split()[0] if output else "EMPTY"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--old-base", required=True)
    parser.add_argument("--old-head", required=True)
    parser.add_argument("--new-base")
    parser.add_argument("--new-head", default="HEAD")
    args = parser.parse_args()

    try:
        root = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").stdout.strip()).resolve()
        old_base = git(root, "rev-parse", f"{args.old_base}^{{commit}}").stdout.strip()
        old_head = git(root, "rev-parse", f"{args.old_head}^{{commit}}").stdout.strip()
        new_base = git(root, "rev-parse", f"{(args.new_base or args.old_base)}^{{commit}}").stdout.strip()
        new_head = git(root, "rev-parse", f"{args.new_head}^{{commit}}").stdout.strip()

        if git(root, "merge-base", "--is-ancestor", old_base, old_head, check=False).returncode != 0:
            raise RuntimeError("Old base is not an ancestor of old head")
        if git(root, "merge-base", "--is-ancestor", new_base, new_head, check=False).returncode != 0:
            raise RuntimeError("New base is not an ancestor of new head")

        old_commits = commit_list(root, old_base, old_head)
        new_commits = commit_list(root, new_base, new_head)
        old_merges = git(root, "rev-list", "--merges", f"{old_base}..{old_head}").stdout.splitlines()
        new_merges = git(root, "rev-list", "--merges", f"{new_base}..{new_head}").stdout.splitlines()

        old_tree = git(root, "rev-parse", f"{old_head}^{{tree}}").stdout.strip()
        new_tree = git(root, "rev-parse", f"{new_head}^{{tree}}").stdout.strip()
        diff = git(root, "diff", "--exit-code", old_head, new_head, check=False)
        range_diff = git(
            root,
            "range-diff",
            f"{old_base}..{old_head}",
            f"{new_base}..{new_head}",
            check=False,
        )

        unsupported_merges = bool(old_merges or new_merges)
        old_patch_ids = [] if unsupported_merges else [patch_id(root, c) for c in old_commits]
        new_patch_ids = [] if unsupported_merges else [patch_id(root, c) for c in new_commits]

        checks: dict[str, Any] = {
            "linear_history_supported": not unsupported_merges,
            "final_tree_equal": old_tree == new_tree,
            "content_diff_empty": diff.returncode == 0,
            "commit_count_equal": len(old_commits) == len(new_commits),
            "ordered_patch_ids_equal": old_patch_ids == new_patch_ids,
        }
        passed = all(checks.values())

        result = {
            "schema_version": 1,
            "passed": passed,
            "repository_root": str(root),
            "old_base": old_base,
            "old_head": old_head,
            "new_base": new_base,
            "new_head": new_head,
            "old_tree": old_tree,
            "new_tree": new_tree,
            "old_commits": old_commits,
            "new_commits": new_commits,
            "old_patch_ids": old_patch_ids,
            "new_patch_ids": new_patch_ids,
            "old_merge_commits": old_merges,
            "new_merge_commits": new_merges,
            "checks": checks,
            "range_diff_exit_code": range_diff.returncode,
            "range_diff": range_diff.stdout.splitlines(),
            "content_diff": diff.stdout.splitlines(),
        }
        print(json.dumps(result, indent=2))
        return 0 if passed else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "passed": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
