#!/usr/bin/env python3
"""Bind a release artifact to one exact run, gate report, commit, locks, and RO-Crate."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys

from provenance_common import lock_hash_map, lock_snapshots, project_root, sha256_file, validate_ro_crate



def inside_project(path: Path, root: Path) -> bool:
    resolved = path.expanduser().resolve()
    root_resolved = root.resolve()
    return resolved == root_resolved or root_resolved in resolved.parents

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--gate-report", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        root = project_root(args.project)
        artifact = Path(args.artifact).expanduser().resolve()
        gate_path = Path(args.gate_report).expanduser().resolve()
        if not inside_project(artifact, root):
            raise ValueError("--artifact must remain inside the project")
        if not inside_project(gate_path, root):
            raise ValueError("--gate-report must remain inside the project")
        run_path = root / "provenance" / "runs" / args.run_id / "run.json"
        crate_path = run_path.parent / "ro-crate-metadata.json"
        for path in (artifact, gate_path, run_path, crate_path):
            if not path.is_file():
                raise FileNotFoundError(path)
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
        run = json.loads(run_path.read_text(encoding="utf-8"))
        if gate.get("passed") is not True or gate.get("run_id") != args.run_id:
            raise ValueError("gate report does not approve the selected run")
        if run.get("git", {}).get("commit") != gate.get("current_commit"):
            raise ValueError("run commit and gate commit differ")
        crate_ok, crate_errors = validate_ro_crate(crate_path, args.run_id)
        if not crate_ok:
            raise ValueError(f"invalid RO-Crate: {crate_errors}")
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        ).stdout.strip()
        if commit != gate.get("current_commit"):
            raise ValueError("current HEAD changed after gate execution")
        locks = lock_hash_map(lock_snapshots(root, 8 * 1024 * 1024 * 1024))
        if locks != gate.get("current_lock_hashes"):
            raise ValueError("lock files changed after gate execution")
        evidence = {
            "schema_version": 1,
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "project_commit": commit,
            "run_id": args.run_id,
            "lock_hashes": locks,
            "subjects": {
                "artifact": {"path": artifact.name, "sha256": sha256_file(artifact), "size_bytes": artifact.stat().st_size},
                "gate_report": {"path": gate_path.name, "sha256": sha256_file(gate_path)},
                "run_json": {"path": run_path.relative_to(root).as_posix(), "sha256": sha256_file(run_path)},
                "ro_crate": {"path": crate_path.relative_to(root).as_posix(), "sha256": sha256_file(crate_path)},
            },
        }
        output = Path(args.output).expanduser().resolve()
        if not inside_project(output, root):
            raise ValueError("--output must remain inside the project")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "created": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
