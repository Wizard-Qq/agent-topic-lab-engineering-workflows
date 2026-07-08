#!/usr/bin/env python3
"""Run isolated unittest targets with process-tree timeouts and a structured summary."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from typing import Any

WORKSPACE_TESTS = [
    "test_custom_profile_uses_own_record_id",
    "test_dry_run_and_execute_use_same_default_record_id",
    "test_inspection_limits_content_and_resources",
    "test_memory_write_refuses_existing_index_drift",
    "test_obvious_secret_is_rejected",
    "test_os_metadata_is_ignored_with_warning",
    "test_project_and_memory_lifecycle",
    "test_repeated_merge_is_noop",
    "test_reserved_marker_injection_is_rejected",
    "test_unicode_profile_id_is_normalized_to_ascii",
    "test_unicode_workspace_profile_placement_and_validation",
    "test_validate_incomplete_explicit_root",
    "test_validator_detects_corruption_and_extra_entry",
    "test_validator_detects_duplicate_record_ids",
]
DEFAULT_TARGETS = [
    "tests.test_git_scripts",
    "tests.test_project_scripts",
    *[
        f"tests.test_workspace_governance.WorkspaceGovernanceTests.{name}"
        for name in WORKSPACE_TESTS
    ],
    "tests.test_harness_loop",
    "tests.test_audit_regressions",
    "tests.test_reproducible_scaffolding",
    "tests.test_release_invariants",
    "tests.test_package",
]


def terminate_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def run_target(root: Path, target: str, verbose: bool, timeout_seconds: float) -> dict[str, Any]:
    started = time.monotonic()
    argv = [sys.executable, "-m", "unittest"]
    if verbose:
        argv.append("-v")
    argv.append(target)
    kwargs: dict[str, Any] = {
        "cwd": str(root),
        "text": True,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(argv, **kwargs)
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        terminate_tree(proc)
        stdout, stderr = proc.communicate()
    return {
        "target": target,
        "returncode": proc.returncode,
        "passed": proc.returncode == 0 and not timed_out,
        "timed_out": timed_out,
        "duration_seconds": round(time.monotonic() - started, 3),
        "stdout": stdout.splitlines(),
        "stderr": stderr.splitlines(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--module", dest="targets", action="append", default=[], help="unittest target; may be repeated")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--verbose-tests", action="store_true")
    parser.add_argument("--timeout-seconds", type=float, default=90.0)
    parser.add_argument("--keep-going", action="store_true", help="Continue after a failed target in sequential mode")
    parser.add_argument("--no-progress", action="store_true")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    targets = args.targets or DEFAULT_TARGETS
    if args.jobs < 1:
        print(json.dumps({"schema_version": 1, "ok": False, "error": "--jobs must be at least 1"}, indent=2))
        return 2
    if args.timeout_seconds <= 0:
        print(json.dumps({"schema_version": 1, "ok": False, "error": "--timeout-seconds must be positive"}, indent=2))
        return 2

    started = time.monotonic()
    results: list[dict[str, Any]] = []
    try:
        if args.jobs == 1:
            for index, target in enumerate(targets, 1):
                if not args.no_progress:
                    print(f"[{index}/{len(targets)}] {target}", file=sys.stderr, flush=True)
                result = run_target(root, target, args.verbose_tests, args.timeout_seconds)
                results.append(result)
                if not args.no_progress:
                    state = "PASS" if result["passed"] else ("TIMEOUT" if result["timed_out"] else "FAIL")
                    print(f"  {state} {result['duration_seconds']}s", file=sys.stderr, flush=True)
                if not result["passed"] and not args.keep_going:
                    break
        else:
            with ThreadPoolExecutor(max_workers=min(args.jobs, len(targets))) as pool:
                futures = {
                    pool.submit(run_target, root, target, args.verbose_tests, args.timeout_seconds): target
                    for target in targets
                }
                for future in as_completed(futures):
                    result = future.result()
                    results.append(result)
                    if not args.no_progress:
                        state = "PASS" if result["passed"] else ("TIMEOUT" if result["timed_out"] else "FAIL")
                        print(f"{state} {result['target']} {result['duration_seconds']}s", file=sys.stderr, flush=True)
            results.sort(key=lambda item: targets.index(item["target"]))

        completed_targets = {item["target"] for item in results}
        not_run = [target for target in targets if target not in completed_targets]
        ok = len(results) == len(targets) and all(item["passed"] for item in results)
        summary = {
            "schema_version": 1,
            "ok": ok,
            "root": str(root),
            "jobs": min(args.jobs, len(targets)),
            "duration_seconds": round(time.monotonic() - started, 3),
            "targets_requested": len(targets),
            "targets_completed": len(results),
            "not_run": not_run,
            "results": results,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
