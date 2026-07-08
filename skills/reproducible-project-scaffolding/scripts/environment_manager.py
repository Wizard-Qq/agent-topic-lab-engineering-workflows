#!/usr/bin/env python3
"""Plan or execute micromamba, uv, renv, and OCI image lifecycle actions with evidence."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from typing import Any

from provenance_common import inspect_oci_attestations, lock_hash_map, lock_snapshots, project_root, sha256_file
from runtime_security import atomic_json, run_process


def load_toml(path: Path) -> dict[str, Any]:
    import tomllib

    with path.open("rb") as handle:
        return tomllib.load(handle)


def git_commit(root: Path) -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else None


def base_image(root: Path) -> str:
    match = re.search(
        r"^ARG\s+BASE_IMAGE=([^\s]+)",
        (root / "containers" / "Dockerfile").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    if not match:
        raise ValueError("Dockerfile must declare ARG BASE_IMAGE")
    return match.group(1)


def locked_image(root: Path, relative: str) -> str:
    data = json.loads((root / relative).read_text(encoding="utf-8"))
    image = str(data.get("image", ""))
    digest = str(data.get("digest", ""))
    if not image or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Container lock is missing an immutable image digest")
    return f"{image}@{digest}"


def default_platforms(config: dict[str, Any]) -> list[str]:
    if config.get("project", {}).get("profile") == "bioinformatics":
        return ["linux-64", "osx-64", "osx-arm64"]
    return ["linux-64", "osx-64", "osx-arm64", "win-64"]


def plan(root: Path, action: str, platforms: list[str]) -> list[tuple[str, list[str]]]:
    config = load_toml(root / ".harness" / "project.toml")
    environments = config["environments"]
    prefix = root / ".envs" / "main"
    micromamba_run = ["micromamba", "run", "-p", str(prefix)]
    if action == "bootstrap":
        return [
            ("conda", ["micromamba", "create", "-y", "-p", str(prefix), "-f", str(root / environments["conda_spec"])]),
            ("python", [*micromamba_run, "uv", "sync", "--project", str(root / "python")]),
            ("r", [*micromamba_run, "Rscript", str(root / "R" / "bootstrap.R")]),
        ]
    if action == "lock":
        conda = ["conda-lock", "lock", "--file", str(root / environments["conda_spec"]), "--lockfile", str(root / environments["conda_lock"])]
        if prefix.exists():
            conda = [*micromamba_run, *conda]
        for value in platforms:
            conda.extend(["--platform", value])
        uv = [*micromamba_run, "uv", "lock", "--project", str(root / "python")] if prefix.exists() else ["uv", "lock", "--project", str(root / "python")]
        r = [*micromamba_run, "Rscript", "-e", "setwd('R'); renv::snapshot(prompt=FALSE)"] if prefix.exists() else ["Rscript", "-e", "setwd('R'); renv::snapshot(prompt=FALSE)"]
        return [
            ("conda", conda),
            ("python", uv),
            ("r", r),
            ("container", ["docker", "buildx", "imagetools", "inspect", base_image(root)]),
        ]
    if action == "restore":
        return [
            ("conda", ["conda-lock", "install", "--micromamba", "--prefix", str(prefix), str(root / environments["conda_lock"])]),
            ("python", [*micromamba_run, "uv", "sync", "--project", str(root / "python"), "--frozen"]),
            ("r", [*micromamba_run, "Rscript", "-e", "setwd('R'); renv::restore(prompt=FALSE)"]),
        ]
    if action == "container-build":
        project = config.get("project", {})
        image = locked_image(root, environments["container_lock"])
        slug = project.get("slug", "project")
        version = project.get("version", "dev")
        oci_path = root / "dist" / f"{slug}-{version}.oci.tar"
        metadata_path = root / "provenance" / "reports" / "container-build-metadata.json"
        return [
            (
                "container",
                [
                    "docker",
                    "buildx",
                    "build",
                    "--attest=type=provenance,mode=max",
                    "--attest=type=sbom",
                    "--metadata-file",
                    str(metadata_path),
                    "--output",
                    f"type=oci,dest={oci_path}",
                    "--build-arg",
                    f"BASE_IMAGE={image}",
                    "-f",
                    str(root / "containers" / "Dockerfile"),
                    str(root),
                ],
            )
        ]
    return []


def contains_attestation_metadata(value: Any) -> tuple[bool, bool]:
    provenance = False
    sbom = False
    if isinstance(value, dict):
        for key, child in value.items():
            lowered = str(key).lower()
            provenance = provenance or "provenance" in lowered
            sbom = sbom or "sbom" in lowered
            child_prov, child_sbom = contains_attestation_metadata(child)
            provenance = provenance or child_prov
            sbom = sbom or child_sbom
    elif isinstance(value, list):
        for child in value:
            child_prov, child_sbom = contains_attestation_metadata(child)
            provenance = provenance or child_prov
            sbom = sbom or child_sbom
    elif isinstance(value, str):
        provenance = "provenance" in value.lower()
        sbom = "sbom" in value.lower()
    return provenance, sbom



def write_evidence(root: Path, name: str, layers: list[dict[str, Any]], extra: dict[str, Any] | None = None) -> Path:
    evidence = {
        "schema_version": 2,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "generator": "environment_manager.py",
        "evidence_kind": name.removesuffix(".json"),
        "project_contract_sha256": sha256_file(root / ".harness" / "project.toml"),
        "status": "passed" if layers and all(item.get("status") == "passed" for item in layers) else "failed",
        "git_commit": git_commit(root),
        "lock_hashes": lock_hash_map(lock_snapshots(root, 8 * 1024 * 1024 * 1024)),
        "platform": {"system": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
        "layers": layers,
    }
    if extra:
        evidence.update(extra)
    path = root / ".harness" / "evidence" / name
    atomic_json(path, evidence)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["inspect", "bootstrap", "lock", "restore", "container-build"])
    parser.add_argument("--project", default=".")
    parser.add_argument("--platform", action="append", default=[])
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--max-capture-bytes", type=int, default=1024 * 1024)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args()
    try:
        root = project_root(args.project)
        if args.timeout <= 0:
            raise ValueError("--timeout must be positive")
        if args.max_capture_bytes <= 0:
            raise ValueError("--max-capture-bytes must be positive")
        config = load_toml(root / ".harness" / "project.toml")
        platforms = args.platform or default_platforms(config)
        steps = plan(root, args.action, platforms)
        tools = {name: shutil.which(name) for name in ["micromamba", "conda-lock", "uv", "Rscript", "docker", "git"]}
        result: dict[str, Any] = {
            "schema_version": 2,
            "project_root": str(root),
            "action": args.action,
            "platforms": platforms,
            "tools": tools,
            "planned_steps": [{"layer": layer, "argv": argv} for layer, argv in steps],
            "dry_run": not args.execute,
            "executed_steps": [],
            "completed": args.action == "inspect",
        }
        if args.action == "inspect":
            print(json.dumps(result, indent=2))
            return 0
        missing = sorted({argv[0] for _, argv in steps if not shutil.which(argv[0])})
        result["missing_tools"] = missing
        if args.execute:
            if args.confirm_project != str(root):
                raise ValueError("Exact project confirmation required")
            if missing:
                raise RuntimeError(f"Missing tools: {missing}")
            layers: list[dict[str, Any]] = []
            container_extra: dict[str, Any] = {}
            for layer, argv in steps:
                process = run_process(argv, root, args.timeout, max_capture_bytes=args.max_capture_bytes).to_dict()
                item = {"layer": layer, "status": "passed" if process["returncode"] == 0 else "failed", "process": process}
                layers.append(item)
                result["executed_steps"].append(item)
                if process["returncode"]:
                    result["completed"] = False
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    return 3
                if args.action == "lock" and layer == "container":
                    text = "\n".join(process["stdout_tail"] + process["stderr_tail"])
                    match = re.search(r"Digest:\s*(sha256:[0-9a-f]{64})", text, re.I)
                    if not match:
                        raise RuntimeError("No immutable Docker digest found")
                    target = root / config["environments"]["container_lock"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    atomic_json(target, {"schema_version": 1, "image": base_image(root), "digest": match.group(1).lower()})
            if args.action == "restore":
                evidence = write_evidence(root, "environment-restore.json", layers)
                result["evidence"] = str(evidence.relative_to(root))
            elif args.action == "container-build":
                metadata_path = root / "provenance" / "reports" / "container-build-metadata.json"
                project = config.get("project", {})
                oci_path = root / "dist" / f"{project.get('slug', 'project')}-{project.get('version', 'dev')}.oci.tar"
                if not oci_path.is_file():
                    raise RuntimeError(f"Expected OCI image archive was not produced: {oci_path}")
                attestation_evidence = inspect_oci_attestations(oci_path)
                metadata_hash = sha256_file(metadata_path) if metadata_path.is_file() else None
                container_extra = {
                    "oci_artifact": {
                        "path": oci_path.relative_to(root).as_posix(),
                        "sha256": sha256_file(oci_path),
                        "size_bytes": oci_path.stat().st_size,
                    },
                    "metadata_file": {
                        "path": metadata_path.relative_to(root).as_posix(),
                        "sha256": metadata_hash,
                    } if metadata_path.is_file() else None,
                    "attestations": attestation_evidence,
                }
                verified = attestation_evidence["provenance_verified"] and attestation_evidence["sbom_verified"]
                layers[0]["status"] = "passed" if verified else "failed"
                evidence = write_evidence(root, "container-build.json", layers, container_extra)
                result["evidence"] = str(evidence.relative_to(root))
                if not verified:
                    raise RuntimeError("OCI archive does not contain both provenance and SBOM attestations")
            result["completed"] = True
            result["dry_run"] = False
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "completed": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
