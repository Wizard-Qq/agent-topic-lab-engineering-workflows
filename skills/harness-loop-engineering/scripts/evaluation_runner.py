#!/usr/bin/env python3
"""Run a deterministic command repeatedly and emit a content-addressed evaluation record."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import statistics
import sys

from harness_common import atomic_json, project_root
from runtime_security import run_process, sha256_file


def parse_argv(raw: str) -> list[str]:
    value = json.loads(raw)
    if not isinstance(value, list) or not value or not all(isinstance(x, str) and x for x in value):
        raise ValueError("--command-json must be a non-empty JSON string array")
    return value


def evaluation_set_digest(root: Path, value: str) -> tuple[str, str]:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    if path.is_file():
        return path.relative_to(root).as_posix() if root in path.parents else str(path), sha256_file(path)
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return value, digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--command-json", required=True)
    parser.add_argument("--evaluation-set", required=True)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--timeout-sec", type=float, default=300)
    parser.add_argument("--max-capture-bytes", type=int, default=262144)
    parser.add_argument("--output")
    args = parser.parse_args()
    try:
        root = project_root(Path(args.project))
        if args.timeout_sec <= 0:
            raise ValueError("--timeout-sec must be positive")
        if args.max_capture_bytes <= 0:
            raise ValueError("--max-capture-bytes must be positive")
        if args.trials < 1 or args.trials > 100:
            raise ValueError("--trials must be between 1 and 100")
        argv = parse_argv(args.command_json)
        set_name, set_hash = evaluation_set_digest(root, args.evaluation_set)
        samples = []
        for index in range(args.trials):
            result = run_process(
                argv,
                cwd=root,
                timeout_seconds=args.timeout_sec,
                max_capture_bytes=args.max_capture_bytes,
            ).to_dict()
            samples.append(
                {
                    "trial": index + 1,
                    "passed": result["returncode"] == 0 and not result["timed_out"],
                    "returncode": result["returncode"],
                    "timed_out": result["timed_out"],
                    "duration_seconds": result["duration_seconds"],
                    "stdout_sha256": result["stdout_sha256"],
                    "stderr_sha256": result["stderr_sha256"],
                    "redactions": result["redactions"],
                }
            )
        durations = [float(item["duration_seconds"]) for item in samples]
        passes = sum(1 for item in samples if item["passed"])
        record = {
            "schema_version": 1,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "evaluation_set": set_name,
            "evaluation_set_sha256": set_hash,
            "trials": args.trials,
            "command_sha256": hashlib.sha256(json.dumps(argv, separators=(",", ":")).encode()).hexdigest(),
            "metrics": {
                "pass_rate": passes / args.trials,
                "mean_duration_seconds": statistics.fmean(durations),
                "median_duration_seconds": statistics.median(durations),
            },
            "samples": samples,
            "required_checks": {
                "all_trials_completed": len(samples) == args.trials,
                "no_timeouts": not any(item["timed_out"] for item in samples),
            },
        }
        if args.output:
            output = Path(args.output).expanduser()
            if not output.is_absolute():
                output = root / output
            output = output.resolve()
            if output != root and root not in output.parents:
                raise ValueError("--output must remain inside the project")
            atomic_json(output, record)
            record["output"] = output.relative_to(root).as_posix()
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
