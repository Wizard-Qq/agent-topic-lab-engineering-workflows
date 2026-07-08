#!/usr/bin/env python3
"""Validate current release-candidate evidence against the exact current commit and locks."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

from provenance_common import (
    REQUIRED_LOCK_PATHS,
    inspect_oci_attestations,
    lock_hash_map,
    lock_snapshots,
    project_root,
    sha256_file,
    snapshot,
    snapshot_is_complete,
    snapshot_matches,
    validate_ro_crate,
)

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----", re.I),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_-]{20,}\b"),
]


def load_toml(path: Path) -> dict[str, Any]:
    import tomllib

    with path.open("rb") as handle:
        return tomllib.load(handle)


def git(root: Path, *args: str) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def validate_lock_structure(root: Path) -> dict[str, tuple[bool, Any]]:
    result: dict[str, tuple[bool, Any]] = {}
    conda_path = root / "env" / "conda-lock.yml"
    if conda_path.is_file():
        text = conda_path.read_text(encoding="utf-8", errors="replace")
        result["conda_lock_structure"] = (
            "metadata:" in text and "package:" in text and bool(re.search(r"(?m)^\s*-\s+name:\s+\S+", text)),
            "requires metadata, package, and at least one package entry",
        )
    else:
        result["conda_lock_structure"] = (False, "missing")

    uv_path = root / "python" / "uv.lock"
    try:
        uv_data = load_toml(uv_path)
        result["uv_lock_structure"] = (
            isinstance(uv_data.get("version"), int)
            and isinstance(uv_data.get("package"), list)
            and bool(uv_data.get("package")),
            {"version": uv_data.get("version"), "package_count": len(uv_data.get("package", []))},
        )
    except Exception as exc:
        result["uv_lock_structure"] = (False, str(exc))

    renv_path = root / "R" / "renv.lock"
    try:
        renv_data = json.loads(renv_path.read_text(encoding="utf-8"))
        result["renv_lock_structure"] = (
            isinstance(renv_data.get("R", {}).get("Version"), str)
            and isinstance(renv_data.get("Packages"), dict),
            {"R": renv_data.get("R", {}).get("Version"), "package_count": len(renv_data.get("Packages", {}))},
        )
    except Exception as exc:
        result["renv_lock_structure"] = (False, str(exc))

    container_path = root / "containers" / "base-image.lock.json"
    try:
        container = json.loads(container_path.read_text(encoding="utf-8"))
        digest = str(container.get("digest", ""))
        result["container_lock_structure"] = (
            bool(container.get("image")) and bool(re.fullmatch(r"sha256:[0-9a-f]{64}", digest)),
            {"image": container.get("image"), "digest": digest},
        )
    except Exception as exc:
        result["container_lock_structure"] = (False, str(exc))
    return result


def evidence_matches(
    path: Path,
    current_commit: str,
    current_locks: dict[str, str],
    required_layers: set[str],
    root: Path,
    expected_kind: str,
) -> tuple[bool, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, str(exc)
    observed_locks = data.get("lock_hashes", {})
    layers = data.get("layers", [])
    passed_layers = {item.get("layer") for item in layers if item.get("status") == "passed"}
    process_errors: list[str] = []
    for item in layers:
        if item.get("layer") not in required_layers:
            continue
        process = item.get("process", {})
        if not isinstance(process.get("argv"), list) or not process.get("argv"):
            process_errors.append(f"{item.get('layer')}: missing argv evidence")
        if process.get("returncode") != 0 or process.get("timed_out") is not False:
            process_errors.append(f"{item.get('layer')}: process did not complete successfully")
        for key in ("stdout_sha256", "stderr_sha256"):
            if not re.fullmatch(r"[0-9a-f]{64}", str(process.get(key, ""))):
                process_errors.append(f"{item.get('layer')}: invalid {key}")
    contract = root / ".harness" / "project.toml"
    extra_errors: list[str] = []
    if expected_kind == "container-build":
        artifact = data.get("oci_artifact", {})
        artifact_path = artifact.get("path")
        if not isinstance(artifact_path, str) or not (root / artifact_path).is_file():
            extra_errors.append("container OCI artifact is missing")
        elif sha256_file(root / artifact_path) != artifact.get("sha256"):
            extra_errors.append("container OCI artifact hash changed")
        attestations = data.get("attestations", {})
        if isinstance(artifact_path, str) and (root / artifact_path).is_file():
            actual_attestations = inspect_oci_attestations(root / artifact_path)
        else:
            actual_attestations = {}
        if attestations.get("provenance_verified") is not True or attestations.get("sbom_verified") is not True:
            extra_errors.append("container evidence does not claim verified attestations")
        if actual_attestations.get("provenance_verified") is not True or actual_attestations.get("sbom_verified") is not True:
            extra_errors.append("container OCI archive does not independently verify both attestations")
    ok = (
        data.get("schema_version") == 2
        and data.get("generator") == "environment_manager.py"
        and data.get("evidence_kind") == expected_kind
        and data.get("status") == "passed"
        and data.get("git_commit") == current_commit
        and observed_locks == current_locks
        and data.get("project_contract_sha256") == sha256_file(contract)
        and required_layers <= passed_layers
        and not process_errors
        and not extra_errors
    )
    return ok, {
        "path": str(path),
        "schema_version": data.get("schema_version"),
        "generator": data.get("generator"),
        "evidence_kind": data.get("evidence_kind"),
        "status": data.get("status"),
        "git_commit": data.get("git_commit"),
        "layers": sorted(passed_layers),
        "lock_hashes_match": observed_locks == current_locks,
        "process_errors": process_errors,
        "extra_errors": extra_errors,
    }


def validate_run(
    root: Path,
    run_id: str,
    current_commit: str,
    current_tree: str,
    current_locks: dict[str, str],
    require_inputs: bool,
    require_outputs: bool,
    max_hash_bytes: int,
    max_files: int,
) -> tuple[bool, dict[str, Any]]:
    run_path = root / "provenance" / "runs" / run_id / "run.json"
    errors: list[str] = []
    if not run_path.is_file():
        return False, {"run_id": run_id, "errors": ["run.json is missing"]}
    try:
        data = json.loads(run_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {"run_id": run_id, "errors": [f"invalid run JSON: {exc}"]}
    if data.get("status") != "passed" or data.get("returncode") != 0:
        errors.append("run did not pass")
    git_data = data.get("git", {})
    if git_data.get("commit") != current_commit:
        errors.append("run commit does not equal current HEAD")
    if git_data.get("tree") != current_tree:
        errors.append("run tree does not equal current tree")
    if git_data.get("dirty") is not False:
        errors.append("run was created from a dirty source tree")
    contract = root / ".harness" / "project.toml"
    if data.get("project_contract_sha256") != sha256_file(contract):
        errors.append("project contract changed after the run")
    if lock_hash_map(data.get("environment_locks", [])) != current_locks:
        errors.append("run lock hashes do not equal current lock hashes")

    inputs = data.get("inputs", [])
    outputs = data.get("outputs", [])
    if require_inputs and not inputs:
        errors.append("strict run requires declared inputs")
    if require_outputs and not outputs:
        errors.append("strict run requires declared outputs")
    for kind, items in (("input", inputs), ("output", outputs)):
        for item in items:
            if not snapshot_is_complete(item):
                errors.append(f"{kind} evidence is incomplete: {item.get('path')}")
                continue
            relative = item.get("path")
            if not isinstance(relative, str) or relative.startswith("external://"):
                errors.append(f"external {kind} is not allowed in strict release evidence")
                continue
            current = snapshot(root / relative, root, max_hash_bytes, max_files)
            if not snapshot_matches(item, current):
                errors.append(f"current {kind} does not match recorded evidence: {relative}")

    crate_path = run_path.parent / str(data.get("ro_crate", "ro-crate-metadata.json"))
    crate_ok, crate_errors = validate_ro_crate(crate_path, run_id)
    if not crate_ok:
        errors.extend(f"RO-Crate: {value}" for value in crate_errors)
    return not errors, {
        "run_id": run_id,
        "run_json": str(run_path.relative_to(root)),
        "errors": errors,
        "input_count": len(inputs),
        "output_count": len(outputs),
        "crate_valid": crate_ok,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--run-id")
    parser.add_argument("--report")
    parser.add_argument("--max-scan-bytes", type=int, default=4 * 1024 * 1024)
    parser.add_argument("--max-hash-bytes", type=int, default=8 * 1024 * 1024 * 1024)
    parser.add_argument("--max-files", type=int, default=100000)
    args = parser.parse_args()
    try:
        root = project_root(args.project)
        config = load_toml(root / ".harness" / "project.toml")
        reproducibility = config.get("reproducibility", {})
        checks: list[dict[str, Any]] = []

        def add(name: str, passed: bool, severity: str, detail: Any = None) -> None:
            checks.append({"name": name, "passed": bool(passed), "severity": severity, "detail": detail})

        required_paths = [
            ".harness/project.toml",
            ".harness/loop.toml",
            "env/environment.yml",
            "python/pyproject.toml",
            "R/bootstrap.R",
            "containers/Dockerfile",
        ]
        add("required_project_files", all((root / path).is_file() for path in required_paths), "error", required_paths)

        current_lock_items = lock_snapshots(root, args.max_hash_bytes)
        current_locks = lock_hash_map(current_lock_items)
        for relative in REQUIRED_LOCK_PATHS:
            add(
                f"lock:{relative}",
                relative in current_locks,
                "error" if args.strict else "warning",
                next((item for item in current_lock_items if item.get("path") == relative), None),
            )
        for name, (passed, detail) in validate_lock_structure(root).items():
            add(name, passed, "error" if args.strict else "warning", detail)

        git_rc, current_commit, git_error = git(root, "rev-parse", "HEAD")
        tree_rc, current_tree, tree_error = git(root, "rev-parse", "HEAD^{tree}")
        add("git_commit_available", git_rc == 0 and bool(current_commit), "error" if args.strict else "warning", git_error)
        add("git_tree_available", tree_rc == 0 and bool(current_tree), "error" if args.strict else "warning", tree_error)
        status_rc, status, status_error = git(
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
        add("clean_git", status_rc == 0 and not status, "error" if args.strict else "warning", status or status_error)

        environment_ok, environment_detail = evidence_matches(
            root / ".harness" / "evidence" / "environment-restore.json",
            current_commit,
            current_locks,
            {"conda", "python", "r"},
            root,
            "environment-restore",
        )
        container_ok, container_detail = evidence_matches(
            root / ".harness" / "evidence" / "container-build.json",
            current_commit,
            current_locks,
            {"container"},
            root,
            "container-build",
        )
        add("environment_restore_evidence", environment_ok, "error" if args.strict else "warning", environment_detail)
        add("container_build_evidence", container_ok, "error" if args.strict else "warning", container_detail)

        run_id = args.run_id
        if args.strict and not run_id:
            add("exact_run_selected", False, "error", "--run-id is required in strict mode")
            run_detail = {"errors": ["no run selected"]}
            run_ok = False
        elif run_id:
            add("exact_run_selected", True, "error", run_id)
            run_ok, run_detail = validate_run(
                root,
                run_id,
                current_commit,
                current_tree,
                current_locks,
                bool(reproducibility.get("require_inputs", args.strict)),
                bool(reproducibility.get("require_outputs", args.strict)),
                args.max_hash_bytes,
                args.max_files,
            )
        else:
            candidates = sorted((root / "provenance" / "runs").glob("*/run.json")) if (root / "provenance" / "runs").exists() else []
            run_ok = bool(candidates)
            run_detail = {"candidate_count": len(candidates)}
        add("successful_traceable_run", run_ok, "error" if args.strict else "warning", run_detail)

        manifest = root / "data" / "manifest.tsv"
        bad_rows: list[int] = []
        if manifest.is_file():
            with manifest.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle, delimiter="\t")
                expected = {"id", "uri", "sha256", "size_bytes", "license", "access_class"}
                add("data_manifest_columns", expected <= set(reader.fieldnames or []), "error", reader.fieldnames)
                for line_number, row in enumerate(reader, 2):
                    digest = row.get("sha256", "")
                    if digest and not re.fullmatch(r"[0-9a-f]{64}", digest):
                        bad_rows.append(line_number)
            add("data_manifest_rows", not bad_rows, "error", bad_rows)

        secret_files: list[str] = []
        for path in root.rglob("*"):
            if not path.is_file() or path.is_symlink() or path.stat().st_size > args.max_scan_bytes:
                continue
            if any(part in {".git", "provenance", ".envs", ".venv"} for part in path.parts):
                continue
            if path.suffix.lower() not in {".md", ".py", ".r", ".toml", ".yaml", ".yml", ".json", ".tsv", ".txt", ".nf", ".cff"}:
                continue
            relative = path.relative_to(root).as_posix()
            if relative in {"tools/harness/reproducibility_gate.py", "tools/harness/provenance_run.py", "tools/harness/runtime_security.py"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if any(pattern.search(text) for pattern in SECRET_PATTERNS):
                secret_files.append(relative)
        add("secret_scan", not secret_files, "error", secret_files)

        version = (root / "VERSION").read_text(encoding="utf-8").strip().split()[0] if (root / "VERSION").is_file() else None
        release_version = json.loads((root / ".release-please-manifest.json").read_text(encoding="utf-8")).get(".") if (root / ".release-please-manifest.json").is_file() else None
        project_version = config.get("project", {}).get("version")
        python_version = load_toml(root / "python" / "pyproject.toml").get("project", {}).get("version") if (root / "python" / "pyproject.toml").is_file() else None
        add(
            "version_consistency",
            bool(version) and len({version, release_version, project_version, python_version}) == 1,
            "error",
            {"VERSION": version, "release_manifest": release_version, "project_toml": project_version, "python_project": python_version},
        )

        workflow_paths = sorted((root / ".github" / "workflows").glob("*.y*ml")) if (root / ".github" / "workflows").is_dir() else []
        unpinned: list[str] = []
        for workflow_path in workflow_paths:
            source = workflow_path.read_text(encoding="utf-8", errors="replace")
            for target in re.findall(r"^\s*-\s+uses:\s+([^\s#]+)", source, re.MULTILINE):
                if not target.startswith("./") and not re.search(r"@[0-9a-f]{40}$", target):
                    unpinned.append(f"{workflow_path.relative_to(root).as_posix()}: {target}")
        add("github_actions_pinned", not unpinned, "error", unpinned)

        blocking = [item for item in checks if not item["passed"] and item["severity"] == "error"]
        warnings = [item for item in checks if not item["passed"] and item["severity"] == "warning"]
        result = {
            "schema_version": 2,
            "project_root": str(root),
            "strict": args.strict,
            "run_id": run_id,
            "current_commit": current_commit,
            "current_tree": current_tree,
            "current_lock_hashes": current_locks,
            "passed": not blocking,
            "blocking_failures": blocking,
            "warnings": warnings,
            "checks": checks,
        }
        if args.report:
            report_path = (root / args.report).resolve()
            if report_path != root and root.resolve() not in report_path.parents:
                raise ValueError("--report must remain inside the project")
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if not blocking else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "passed": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
