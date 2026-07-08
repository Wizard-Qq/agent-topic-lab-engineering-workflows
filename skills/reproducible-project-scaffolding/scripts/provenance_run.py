#!/usr/bin/env python3
"""Execute one bounded command and record redacted, content-addressed provenance."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
import uuid
from typing import Any

from provenance_common import (
    REQUIRED_LOCK_PATHS,
    lock_snapshots,
    project_root,
    snapshot,
)
from runtime_security import atomic_json, redact_text, run_process, sanitize_argv, sanitize_url, sensitive_values_from_env


def git(root: Path, *args: str) -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else None


def git_metadata(root: Path) -> dict[str, Any]:
    status = git(
        root,
        "status",
        "--porcelain=v1",
        "--untracked-files=all",
        "--",
        ".",
        ":(exclude)provenance/runs",
        ":(exclude)provenance/reports",
        ":(exclude)results",
        ":(exclude)dist",
        ":(exclude).harness/evidence",
        ":(exclude).harness/episodes",
    )
    diff = git(root, "diff", "--binary", "HEAD") or ""
    remotes: list[dict[str, str]] = []
    for name in (git(root, "remote") or "").splitlines():
        url = git(root, "config", "--get", f"remote.{name}.url") or ""
        remotes.append({"name": name, "url": sanitize_url(url, sensitive_values_from_env())})
    return {
        "commit": git(root, "rev-parse", "HEAD"),
        "tree": git(root, "rev-parse", "HEAD^{tree}"),
        "branch": git(root, "branch", "--show-current"),
        "dirty": bool(status),
        "status": (status or "").splitlines(),
        "diff_sha256": hashlib.sha256(diff.encode("utf-8")).hexdigest(),
        "remotes": remotes,
    }


def tool_versions(command: list[str]) -> dict[str, Any]:
    names = sorted({command[0], "git", "python", "Rscript", "micromamba", "uv", "docker"})
    result: dict[str, Any] = {}
    for name in names:
        executable = shutil.which(name)
        item: dict[str, Any] = {"executable": executable}
        if executable:
            checked = run_process([executable, "--version"], Path.cwd(), 10, max_capture_bytes=65536)
            text = checked.stdout_tail or checked.stderr_tail
            if checked.returncode == 0 and text:
                item["version"] = text[0][:500]
        result[name] = item
    return result


def ro_crate(run: dict[str, Any]) -> dict[str, Any]:
    input_ids = [{"@id": f"input/{index}"} for index, _ in enumerate(run["inputs"])]
    output_ids = [{"@id": f"output/{index}"} for index, _ in enumerate(run["outputs"])]
    graph: list[dict[str, Any]] = [
        {
            "@id": "ro-crate-metadata.json",
            "@type": "CreativeWork",
            "about": {"@id": "./"},
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": f"Execution provenance {run['run_id']}",
            "datePublished": run["ended_at"],
            "identifier": run["run_id"],
            "hasPart": [{"@id": "run.json"}, {"@id": "stdout.log"}, {"@id": "stderr.log"}, *input_ids, *output_ids],
        },
        {
            "@id": "#run",
            "@type": "CreateAction",
            "identifier": run["run_id"],
            "name": "Recorded command execution",
            "startTime": run["started_at"],
            "endTime": run["ended_at"],
            "actionStatus": "CompletedActionStatus" if run["status"] == "passed" else "FailedActionStatus",
            "object": input_ids,
            "result": output_ids,
        },
        {"@id": "run.json", "@type": "File", "encodingFormat": "application/json"},
        {"@id": "stdout.log", "@type": "File", "encodingFormat": "text/plain"},
        {"@id": "stderr.log", "@type": "File", "encodingFormat": "text/plain"},
    ]
    for kind, items in (("input", run["inputs"]), ("output", run["outputs"])):
        for index, item in enumerate(items):
            node: dict[str, Any] = {
                "@id": f"{kind}/{index}",
                "@type": "File" if item.get("type") == "file" else "Dataset",
                "name": item.get("path"),
            }
            if item.get("sha256"):
                node["sha256"] = item["sha256"]
            if item.get("manifest_sha256"):
                node["sha256"] = item["manifest_sha256"]
            if item.get("size_bytes") is not None:
                node["contentSize"] = item["size_bytes"]
            graph.append(node)
    return {"@context": "https://w3id.org/ro/crate/1.1/context", "@graph": graph}


def parse_parameters(values: list[str]) -> tuple[dict[str, str], int]:
    result: dict[str, str] = {}
    redactions = 0
    secrets = sensitive_values_from_env()
    for value in values:
        if "=" not in value:
            raise ValueError("--parameter values must use name=value")
        key, raw = value.split("=", 1)
        clean, count = redact_text(raw, secrets)
        if any(token in key.lower() for token in ("token", "secret", "password", "key", "credential")):
            clean = "<REDACTED>"
            count += 1
        result[key] = clean
        redactions += count
    return result, redactions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--input", action="append", default=[])
    parser.add_argument("--output", action="append", default=[])
    parser.add_argument("--allow-external-input", action="store_true")
    parser.add_argument("--seed")
    parser.add_argument("--parameter", action="append", default=[])
    parser.add_argument("--timeout", type=int, default=86400)
    parser.add_argument("--max-hash-bytes", type=int, default=8 * 1024 * 1024 * 1024)
    parser.add_argument("--max-files", type=int, default=100000)
    parser.add_argument("--max-capture-bytes", type=int, default=1024 * 1024)
    parser.add_argument("--result-file")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        root = project_root(args.project)
        if args.timeout <= 0:
            raise ValueError("--timeout must be positive")
        if args.max_hash_bytes <= 0 or args.max_files <= 0 or args.max_capture_bytes <= 0:
            raise ValueError("hash, file-count, and capture budgets must be positive")
        command = list(args.command)
        if command and command[0] == "--":
            command = command[1:]
        if not command:
            raise ValueError("a command is required after --")
        input_paths = [Path(value).expanduser().resolve() for value in args.input]
        output_paths = [Path(value).expanduser().resolve() for value in args.output]
        for path in input_paths:
            if root.resolve() not in path.parents and path != root.resolve() and not args.allow_external_input:
                raise ValueError(f"external input requires --allow-external-input: {path}")
        started_at = dt.datetime.now(dt.timezone.utc).isoformat()
        run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        run_dir = root / "provenance" / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        inputs = [snapshot(path, root, args.max_hash_bytes, args.max_files) for path in input_paths]
        git_info = git_metadata(root)
        locks = lock_snapshots(root, args.max_hash_bytes)
        parameters, parameter_redactions = parse_parameters(args.parameter)
        command_clean, command_redactions = sanitize_argv(command, sensitive_values_from_env())
        project_contract = root / ".harness" / "project.toml"
        process = run_process(command, root, args.timeout, max_capture_bytes=args.max_capture_bytes)
        outputs = [snapshot(path, root, args.max_hash_bytes, args.max_files) for path in output_paths]
        ended_at = dt.datetime.now(dt.timezone.utc).isoformat()
        status = "passed" if process.returncode == 0 else "failed"
        run: dict[str, Any] = {
            "schema_version": 2,
            "run_id": run_id,
            "status": status,
            "started_at": started_at,
            "ended_at": ended_at,
            "duration_seconds": process.duration_seconds,
            "command": command_clean,
            "command_sha256": hashlib.sha256(json.dumps(command_clean, separators=(",", ":")).encode()).hexdigest(),
            "returncode": process.returncode,
            "timed_out": process.timed_out,
            "parameters": parameters,
            "seed": args.seed,
            "inputs": inputs,
            "outputs": outputs,
            "git": git_info,
            "project_contract_sha256": hashlib.sha256(project_contract.read_bytes()).hexdigest(),
            "environment_locks": locks,
            "required_lock_evidence": REQUIRED_LOCK_PATHS,
            "tools": tool_versions(command),
            "platform": {
                "system": platform.system(),
                "release": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            "logs": {
                "stdout_bytes": process.stdout_bytes,
                "stderr_bytes": process.stderr_bytes,
                "stdout_sha256": process.stdout_sha256,
                "stderr_sha256": process.stderr_sha256,
                "stdout_truncated": process.stdout_truncated,
                "stderr_truncated": process.stderr_truncated,
            },
            "redactions": {
                "command": command_redactions,
                "parameters": parameter_redactions,
                "stdout_stderr": process.redactions,
            },
            "ro_crate": "ro-crate-metadata.json",
        }
        (run_dir / "stdout.log").write_text("\n".join(process.stdout_tail) + ("\n" if process.stdout_tail else ""), encoding="utf-8", newline="\n")
        (run_dir / "stderr.log").write_text("\n".join(process.stderr_tail) + ("\n" if process.stderr_tail else ""), encoding="utf-8", newline="\n")
        atomic_json(run_dir / "run.json", run)
        atomic_json(run_dir / "ro-crate-metadata.json", ro_crate(run))
        if args.result_file:
            result_path = (root / args.result_file).resolve()
            if result_path != root and root.resolve() not in result_path.parents:
                raise ValueError("--result-file must remain inside the project")
            atomic_json(result_path, {"run_id": run_id, "run_json": str((run_dir / "run.json").relative_to(root))})
        print(json.dumps(run, ensure_ascii=False, indent=2))
        return 0 if status == "passed" else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "status": "error", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
