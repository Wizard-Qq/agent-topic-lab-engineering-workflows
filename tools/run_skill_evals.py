#!/usr/bin/env python3
"""Run skill trigger/behavior eval definitions through an explicitly configured target-client adapter."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any


def load_cases(root: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for path in sorted((root / "skills").glob("*/evals/evals.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        skill = data.get("skill_name")
        for case in data.get("evals", []):
            cases.append({"skill": skill, "source": path.relative_to(root).as_posix(), **case})
    return cases


def parse_adapter(raw: str) -> list[str]:
    value = json.loads(raw)
    if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
        raise ValueError("--adapter-json must be a non-empty JSON string array")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--adapter-json")
    parser.add_argument("--skill", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout-seconds", type=float, default=180)
    parser.add_argument("--output")
    args = parser.parse_args()
    try:
        root = Path(args.root).resolve()
        cases = load_cases(root)
        if args.skill:
            cases = [case for case in cases if case["skill"] in set(args.skill)]
        if args.limit is not None:
            if args.limit < 1:
                raise ValueError("--limit must be positive")
            cases = cases[: args.limit]
        if not args.adapter_json:
            result = {
                "schema_version": 1,
                "executed": False,
                "case_count": len(cases),
                "skills": sorted({case["skill"] for case in cases}),
                "adapter_contract": {
                    "input": "path to one JSON file containing skill, prompt, expectations, and assertions",
                    "output": "JSON with triggered(bool), selected_skills(list), assertion_results(list[bool]), client metadata",
                },
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        adapter = parse_adapter(args.adapter_json)
        results = []
        for case in cases:
            with tempfile.TemporaryDirectory(prefix="skill-eval-") as temp:
                request = Path(temp) / "request.json"
                request.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
                proc = subprocess.run(
                    [*adapter, str(request)],
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=args.timeout_seconds,
                    check=False,
                )
                try:
                    response = json.loads(proc.stdout)
                except Exception as exc:
                    response = {"error": f"invalid adapter JSON: {exc}", "stderr": proc.stderr[-2000:]}
                assertion_results = response.get("assertion_results", [])
                assertion_count = len(case.get("assertions", []))
                trigger_match = response.get("triggered") is bool(case.get("should_trigger"))
                assertions_pass = (
                    isinstance(assertion_results, list)
                    and len(assertion_results) == assertion_count
                    and all(value is True for value in assertion_results)
                )
                results.append(
                    {
                        "id": case.get("id"),
                        "skill": case["skill"],
                        "adapter_exit_code": proc.returncode,
                        "trigger_match": trigger_match,
                        "assertions_pass": assertions_pass,
                        "passed": proc.returncode == 0 and trigger_match and assertions_pass,
                        "selected_skills": response.get("selected_skills", []),
                        "client": response.get("client"),
                        "model": response.get("model"),
                        "error": response.get("error"),
                    }
                )
        passed = all(item["passed"] for item in results)
        output = {
            "schema_version": 1,
            "executed": True,
            "passed": passed,
            "case_count": len(results),
            "passed_count": sum(1 for item in results if item["passed"]),
            "results": results,
        }
        if args.output:
            path = Path(args.output).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0 if passed else 3
    except subprocess.TimeoutExpired as exc:
        print(json.dumps({"schema_version": 1, "executed": True, "passed": False, "error": f"adapter timeout: {exc}"}, indent=2))
        return 3
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "executed": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
