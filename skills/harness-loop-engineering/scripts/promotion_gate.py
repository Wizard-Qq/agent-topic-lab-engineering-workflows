#!/usr/bin/env python3
"""Compare repeated baseline/candidate evaluations and permit review, never automatic promotion."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any


def load(path: str) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data.get("metrics"), dict):
        raise ValueError("metrics object required")
    if not isinstance(data.get("samples"), list):
        raise ValueError("samples array required")
    return data


def proportion_interval(passed: int, total: int, z: float = 1.96) -> tuple[float, float]:
    if total <= 0:
        raise ValueError("sample count must be positive")
    p = passed / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--primary", default="pass_rate")
    parser.add_argument("--min-improvement", type=float, default=0.0)
    parser.add_argument("--protect", action="append", default=[])
    parser.add_argument("--min-trials", type=int, default=5)
    parser.add_argument("--require-confidence", action="store_true")
    args = parser.parse_args()
    try:
        baseline = load(args.baseline)
        candidate = load(args.candidate)
        if baseline.get("evaluation_set_sha256") != candidate.get("evaluation_set_sha256"):
            raise ValueError("evaluation set digests differ")
        if baseline.get("command_sha256") == candidate.get("command_sha256"):
            # Equal commands are allowed only when the worktree differs, but the gate must report it.
            command_warning = "baseline and candidate command digests are equal"
        else:
            command_warning = None
        if min(int(baseline.get("trials", 0)), int(candidate.get("trials", 0))) < args.min_trials:
            raise ValueError("insufficient trials")
        checks: list[dict[str, Any]] = []
        primary_delta = float(candidate["metrics"][args.primary]) - float(baseline["metrics"][args.primary])
        checks.append({"metric": args.primary, "delta": primary_delta, "passed": primary_delta >= args.min_improvement})
        for specification in args.protect:
            metric, tolerance = specification.rsplit(":", 1)
            delta = float(candidate["metrics"][metric]) - float(baseline["metrics"][metric])
            checks.append({"metric": metric, "delta": delta, "passed": delta >= -float(tolerance)})
        required = candidate.get("required_checks", {})
        checks.append({"metric": "required_checks", "passed": bool(required) and all(value is True for value in required.values())})
        confidence = None
        if args.primary == "pass_rate":
            b_samples = baseline["samples"]
            c_samples = candidate["samples"]
            b_interval = proportion_interval(sum(bool(item.get("passed")) for item in b_samples), len(b_samples))
            c_interval = proportion_interval(sum(bool(item.get("passed")) for item in c_samples), len(c_samples))
            confidence = {"baseline_95": b_interval, "candidate_95": c_interval}
            if args.require_confidence:
                checks.append({"metric": "confidence_separation", "passed": c_interval[0] > b_interval[1]})
        passed = all(item["passed"] for item in checks)
        output = {
            "schema_version": 2,
            "passed": passed,
            "checks": checks,
            "confidence": confidence,
            "warning": command_warning,
            "decision": "eligible_for_review" if passed else "reject_candidate",
            "auto_promote": False,
            "push_performed": False,
            "pull_request_created": False,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0 if passed else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "passed": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
