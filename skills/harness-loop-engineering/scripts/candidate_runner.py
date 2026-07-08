#!/usr/bin/env python3
"""Create and evaluate a bounded repair candidate in isolated Git worktrees."""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

from harness_common import atomic_json, project_root
from runtime_security import (
    filesystem_snapshot,
    is_within_boundary,
    normalize_relative_path,
    run_process,
    sanitize_argv,
    sensitive_values_from_env,
    snapshot_diff,
)


def git(root: Path, *args: str, check: bool = True, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc


def parse_argv(raw: str, name: str) -> list[str]:
    value = json.loads(raw)
    if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
        raise ValueError(f"{name} must be a non-empty JSON string array")
    return value


def allowed(path: str, roots: list[str]) -> bool:
    return is_within_boundary(normalize_relative_path(path), roots)


def metric(result: dict) -> dict:
    return {
        "returncode": result["returncode"],
        "timed_out": result["timed_out"],
        "stdout_sha256": result["stdout_sha256"],
        "stderr_sha256": result["stderr_sha256"],
        "stdout_bytes": result["stdout_bytes"],
        "stderr_bytes": result["stderr_bytes"],
        "redactions": result["redactions"],
    }


def add_detached_worktree(source: Path, destination: Path, ref: str) -> None:
    git(source, "worktree", "add", "--detach", str(destination), ref)


def remove_worktree(source: Path, destination: Path) -> None:
    subprocess.run(
        ["git", "-C", str(source), "worktree", "remove", "--force", str(destination)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def run_evaluation(
    source: Path,
    destination: Path,
    ref: str,
    evaluation: list[str],
    timeout_sec: float,
    patch: str | None = None,
) -> dict:
    add_detached_worktree(source, destination, ref)
    try:
        if patch is not None:
            git(destination, "apply", "--index", "--binary", "-", input_text=patch)
        return run_process(
            evaluation,
            cwd=destination,
            timeout_seconds=timeout_sec,
            max_capture_bytes=1_000_000,
        ).to_dict()
    finally:
        remove_worktree(source, destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--adapter-json", required=True)
    parser.add_argument("--evaluation-json", required=True)
    parser.add_argument("--allow-write", action="append", default=[])
    parser.add_argument("--timeout-sec", type=float, default=900)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args()

    candidate_worktree: Path | None = None
    temporary_root: Path | None = None
    branch: str | None = None
    retain_branch = False
    source_root: Path | None = None
    try:
        root = project_root(Path(args.project))
        source_root = root
        if args.timeout_sec <= 0:
            raise ValueError("--timeout-sec must be positive")
        if git(root, "status", "--porcelain").stdout.strip():
            raise ValueError("Source worktree must be clean")
        adapter = parse_argv(args.adapter_json, "adapter")
        evaluation = parse_argv(args.evaluation_json, "evaluation")
        allowed_roots = sorted({normalize_relative_path(path) for path in args.allow_write})
        if not allowed_roots:
            raise ValueError("At least one --allow-write path is required")

        now = dt.datetime.now(dt.timezone.utc)
        candidate_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:12]}"
        branch = f"harness/candidate-{candidate_id.lower()}"
        proposal_dir = root / ".harness" / "proposals" / candidate_id
        source_commit = git(root, "rev-parse", "HEAD").stdout.strip()
        plan = {
            "schema_version": 2,
            "candidate_id": candidate_id,
            "branch": branch,
            "source_commit": source_commit,
            "allowed_write_paths": allowed_roots,
            "adapter": sanitize_argv(adapter, sensitive_values_from_env())[0],
            "evaluation": sanitize_argv(evaluation, sensitive_values_from_env())[0],
            "dry_run": not args.execute,
            "proposal_dir": str(proposal_dir),
            "evaluation_isolation": "detached-git-worktree",
        }
        if not args.execute:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 0
        if args.confirm_project != str(root):
            raise ValueError("--confirm-project must exactly match the project root")

        temporary_root = Path(tempfile.mkdtemp(prefix="harness-candidate-"))
        baseline_dir = temporary_root / "baseline"
        baseline = run_evaluation(root, baseline_dir, source_commit, evaluation, args.timeout_sec)
        if baseline["returncode"] == 0 and not baseline["timed_out"]:
            raise RuntimeError("Baseline evaluation already passes; no repair candidate is needed")

        candidate_worktree = temporary_root / "candidate"
        git(root, "worktree", "add", "-b", branch, str(candidate_worktree), source_commit)
        before = filesystem_snapshot(candidate_worktree, exclude={".git", ".harness/episodes", ".harness/proposals"})
        adapter_result = run_process(
            adapter,
            cwd=candidate_worktree,
            timeout_seconds=args.timeout_sec,
            max_capture_bytes=1_000_000,
        ).to_dict()
        after = filesystem_snapshot(candidate_worktree, exclude={".git", ".harness/episodes", ".harness/proposals"})
        changes = snapshot_diff(before, after)
        unauthorized = sorted(path for path in changes if not allowed(path, allowed_roots))
        if unauthorized:
            raise RuntimeError("Candidate changed out-of-scope paths: " + ", ".join(unauthorized))
        if adapter_result["returncode"] != 0 or adapter_result["timed_out"]:
            raise RuntimeError("Candidate adapter failed")

        git(candidate_worktree, "add", "-A", "--", *allowed_roots)
        if git(candidate_worktree, "diff", "--cached", "--quiet", check=False).returncode == 0:
            raise RuntimeError("Candidate produced no authorized patch")
        patch = git(candidate_worktree, "diff", "--cached", "--binary", "HEAD").stdout
        changed_paths = git(candidate_worktree, "diff", "--cached", "--name-status", "HEAD").stdout.splitlines()

        evaluation_dir = temporary_root / "evaluation"
        candidate = run_evaluation(root, evaluation_dir, source_commit, evaluation, args.timeout_sec, patch=patch)

        committed = False
        commit_oid = None
        if args.commit:
            if candidate["returncode"] != 0 or candidate["timed_out"]:
                raise RuntimeError("Candidate evaluation did not pass; refusing to commit")
            git(candidate_worktree, "commit", "-m", f"fix(harness): candidate {candidate_id}")
            committed = True
            retain_branch = True
            commit_oid = git(candidate_worktree, "rev-parse", "HEAD").stdout.strip()

        proposal = {
            **plan,
            "dry_run": False,
            "baseline": metric(baseline),
            "adapter_result": metric(adapter_result),
            "candidate": metric(candidate),
            "changed_paths": changed_paths,
            "content_changes": sorted(changes),
            "unauthorized_changes": unauthorized,
            "committed": committed,
            "commit_oid": commit_oid,
            "auto_push": False,
            "auto_pr": False,
        }
        proposal_dir.mkdir(parents=True, exist_ok=False)
        atomic_json(proposal_dir / "proposal.json", proposal)
        (proposal_dir / "candidate.patch").write_text(patch, encoding="utf-8")
        print(json.dumps(proposal, ensure_ascii=False, indent=2))
        return 0 if candidate["returncode"] == 0 and not candidate["timed_out"] else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    finally:
        if candidate_worktree and candidate_worktree.exists() and source_root:
            remove_worktree(source_root, candidate_worktree)
        if temporary_root:
            shutil.rmtree(temporary_root, ignore_errors=True)
        if branch and source_root and not retain_branch:
            subprocess.run(
                ["git", "-C", str(source_root), "branch", "-D", branch],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )


if __name__ == "__main__":
    sys.exit(main())
