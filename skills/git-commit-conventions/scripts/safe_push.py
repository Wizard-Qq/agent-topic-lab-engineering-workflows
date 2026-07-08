#!/usr/bin/env python3
"""Plan or execute one guarded branch push with explicit ref and OID verification."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import uuid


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


def remote_oid(repo: Path, remote: str, full_ref: str) -> str | None:
    proc = git(repo, "ls-remote", "--heads", remote, full_ref, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "Cannot query remote ref")
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not lines:
        return None
    if len(lines) != 1:
        raise RuntimeError("Remote query returned multiple refs for an exact branch")
    oid, ref = lines[0].split(None, 1)
    if ref.strip() != full_ref:
        raise RuntimeError("Remote returned an unexpected ref")
    return oid


def ensure_object(repo: Path, remote: str, full_ref: str, oid: str) -> str | None:
    if git(repo, "cat-file", "-e", f"{oid}^{{commit}}", check=False).returncode == 0:
        return None
    temp_ref = f"refs/codex-safety/{uuid.uuid4().hex}"
    git(repo, "fetch", "--no-tags", "--quiet", "--no-write-fetch-head", remote, f"{full_ref}:{temp_ref}")
    fetched = git(repo, "rev-parse", temp_ref).stdout.strip()
    if fetched != oid:
        git(repo, "update-ref", "-d", temp_ref, check=False)
        raise RuntimeError("Fetched remote ref does not match the observed OID")
    return temp_ref


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--remote", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument(
        "--mode",
        choices=["normal", "force-with-lease"],
        default="normal",
    )
    parser.add_argument("--expected-oid", help="Required for force-with-lease")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument(
        "--allow-fetch",
        action="store_true",
        help="Permit a temporary exact-ref fetch during dry-run when ancestry objects are absent",
    )
    parser.add_argument("--confirm-ref", help="Required on execute; exact refs/heads/... value")
    parser.add_argument("--confirm-head", help="Required on execute; exact local HEAD OID")
    parser.add_argument("--confirm-non-fast-forward", action="store_true")
    args = parser.parse_args()

    temp_ref: str | None = None
    try:
        root = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").stdout.strip()).resolve()
        remotes = git(root, "remote").stdout.splitlines()
        if args.remote not in remotes:
            raise RuntimeError("The requested remote is not configured")

        full_ref = f"refs/heads/{args.branch}"
        if git(root, "check-ref-format", full_ref, check=False).returncode != 0:
            raise RuntimeError("Invalid destination branch name")

        head = git(root, "rev-parse", "HEAD").stdout.strip()
        if args.execute:
            if args.confirm_ref != full_ref:
                raise RuntimeError("--confirm-ref must exactly match the destination ref")
            if args.confirm_head != head:
                raise RuntimeError("--confirm-head must exactly match the current local HEAD")

        observed = remote_oid(root, args.remote, full_ref)
        action: str
        fast_forward: bool | None = None
        requires_fetch = False
        local_metadata_write_performed = False

        if args.mode == "normal":
            if observed is None:
                action = "create"
                fast_forward = True
            else:
                object_known = git(root, "cat-file", "-e", f"{observed}^{{commit}}", check=False).returncode == 0
                if not object_known and not (args.execute or args.allow_fetch):
                    action = "requires-fetch"
                    requires_fetch = True
                else:
                    if not object_known:
                        temp_ref = ensure_object(root, args.remote, full_ref, observed)
                        local_metadata_write_performed = True
                    ancestor = git(root, "merge-base", "--is-ancestor", observed, head, check=False)
                    fast_forward = ancestor.returncode == 0
                    if not fast_forward:
                        raise RuntimeError(
                            "Normal push would not be fast-forward; use an explicitly authorized force-with-lease workflow"
                        )
                    action = "fast-forward"
        else:
            action = "force-with-lease"
            if observed is None:
                raise RuntimeError("Force-with-lease mode requires an existing remote branch")
            if not args.expected_oid:
                raise RuntimeError("--expected-oid is required for force-with-lease")
            if args.expected_oid != observed:
                raise RuntimeError("Expected OID does not match the currently observed remote OID")
            if not args.confirm_non_fast_forward:
                raise RuntimeError("--confirm-non-fast-forward is required for force-with-lease")

        plan = {
            "schema_version": 1,
            "repository_root": str(root),
            "remote": args.remote,
            "destination_ref": full_ref,
            "local_head": head,
            "observed_remote_oid": observed,
            "mode": args.mode,
            "action": action,
            "fast_forward": fast_forward,
            "dry_run": not args.execute,
            "ready": not requires_fetch,
            "requires_fetch": requires_fetch,
            "local_metadata_write_performed": local_metadata_write_performed,
            "push_executed": False,
            "post_push_remote_oid": None,
            "verified": False,
        }

        if requires_fetch:
            print(json.dumps(plan, indent=2))
            return 4

        if args.execute:
            immediately_before = remote_oid(root, args.remote, full_ref)
            if immediately_before != observed:
                raise RuntimeError("Remote ref changed after planning; refusing to push")

            if args.mode == "normal":
                push = git(root, "push", args.remote, f"HEAD:{full_ref}", check=False)
            else:
                push = git(
                    root,
                    "push",
                    f"--force-with-lease={full_ref}:{args.expected_oid}",
                    args.remote,
                    f"HEAD:{full_ref}",
                    check=False,
                )
            if push.returncode != 0:
                raise RuntimeError(push.stderr.strip() or "Push failed")

            post = remote_oid(root, args.remote, full_ref)
            if post != head:
                raise RuntimeError("Post-push remote OID does not equal local HEAD")
            plan.update(
                {
                    "push_executed": True,
                    "post_push_remote_oid": post,
                    "verified": True,
                    "push_stdout": push.stdout.splitlines(),
                    "push_stderr": push.stderr.splitlines(),
                }
            )

        print(json.dumps(plan, indent=2))
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "schema_version": 1,
                    "ok": False,
                    "error": str(exc),
                    "push_executed": False,
                },
                indent=2,
            )
        )
        return 2
    finally:
        if temp_ref:
            git(Path(args.repo), "update-ref", "-d", temp_ref, check=False)


if __name__ == "__main__":
    sys.exit(main())
