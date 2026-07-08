#!/usr/bin/env python3
"""Build an isolated, validated, deterministic plugin archive without mutating the source tree."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

EXCLUDED_PARTS = {"dist", "__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".venv", "venv", "htmlcov", ".idea", ".vscode"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
RELEASE_METADATA = {"MANIFEST.json", "SHA256SUMS"}
FORBIDDEN_RELEASE_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json", "service-account.json"}
FORBIDDEN_RELEASE_SUFFIXES = {".key", ".p12", ".pfx"}


def forbidden_release_path(relative: Path) -> bool:
    name = relative.name.lower()
    if name in FORBIDDEN_RELEASE_NAMES or relative.suffix.lower() in FORBIDDEN_RELEASE_SUFFIXES:
        return True
    if name.startswith(".env.") and name not in {".env.example", ".env.template", ".env.sample"}:
        return True
    return False


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_files(root: Path) -> list[Path]:
    """Return regular package files and reject links/special files before hashing or copying."""
    files: list[Path] = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part in EXCLUDED_PARTS for part in relative.parts):
            continue
        if path.is_symlink():
            raise RuntimeError(f"symbolic links are not allowed in release packages: {relative.as_posix()}")
        if forbidden_release_path(relative):
            raise RuntimeError(f"sensitive local file is not allowed in release packages: {relative.as_posix()}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise RuntimeError(f"non-regular filesystem entry is not allowed: {relative.as_posix()}")
        if path.suffix in EXCLUDED_SUFFIXES or relative.as_posix() in RELEASE_METADATA:
            continue
        files.append(path)
    return sorted(files, key=lambda path: path.relative_to(root).as_posix())


def copy_to_stage(source: Path, stage: Path) -> None:
    for path in source_files(source):
        relative = path.relative_to(source)
        target = stage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target, follow_symlinks=False)


def generate_metadata(stage: Path) -> None:
    version = (stage / "VERSION").read_text(encoding="utf-8").strip().split()[0]
    plugin = json.loads((stage / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
    payload = source_files(stage)
    entries = [
        {
            "path": path.relative_to(stage).as_posix(),
            "size": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in payload
    ]
    manifest = {
        "schema_version": 2,
        "package": plugin["name"],
        "version": version,
        "hash_algorithm": "sha256",
        "files": entries,
    }
    (stage / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    checksum_paths = [*payload, stage / "MANIFEST.json"]
    checksum_paths.sort(key=lambda path: path.relative_to(stage).as_posix())
    (stage / "SHA256SUMS").write_text(
        "\n".join(f"{sha256(path)}  {path.relative_to(stage).as_posix()}" for path in checksum_paths) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def run_tests(root: Path) -> None:
    proc = subprocess.run(
        [sys.executable, str(root / "tools" / "run_test_matrix.py"), "--root", str(root)],
        cwd=str(root),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("Tests failed:\n" + proc.stdout + ("\n" + proc.stderr if proc.stderr else ""))


def run_official_validator(root: Path, required: bool) -> dict[str, object]:
    executable = shutil.which("agentskills")
    if not executable:
        if required:
            raise RuntimeError("agentskills executable is required but unavailable")
        return {"status": "unavailable", "skills": {}}
    results: dict[str, str] = {}
    for skill in sorted((root / "skills").iterdir()):
        if not skill.is_dir():
            continue
        proc = subprocess.run(
            [executable, "validate", str(skill)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Official Agent Skills validation failed for {skill.name}:\n{proc.stdout}\n{proc.stderr}")
        results[skill.name] = "passed"
    return {"status": "passed", "skills": results}


def validate_stage(stage: Path) -> dict[str, object]:
    proc = subprocess.run(
        [sys.executable, str(stage / "tools" / "validate_package.py"), "--root", str(stage)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("Package validation failed:\n" + proc.stdout + ("\n" + proc.stderr if proc.stderr else ""))
    return json.loads(proc.stdout)


def build_zip(stage: Path, output: Path) -> None:
    plugin = json.loads((stage / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
    version = (stage / "VERSION").read_text(encoding="utf-8").strip().split()[0]
    archive_root = f"{plugin['name']}-{version}"
    all_files = [*source_files(stage), stage / "MANIFEST.json", stage / "SHA256SUMS"]
    all_files.sort(key=lambda path: path.relative_to(stage).as_posix())
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in all_files:
            relative = path.relative_to(stage).as_posix()
            info = zipfile.ZipInfo(f"{archive_root}/{relative}", date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100644 & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--output")
    parser.add_argument("--run-tests", action="store_true")
    parser.add_argument("--run-official-validator", action="store_true")
    parser.add_argument("--require-official-validator", action="store_true")
    args = parser.parse_args()
    try:
        root = Path(args.root).resolve()
        if args.run_tests:
            run_tests(root)
        official = (
            run_official_validator(root, args.require_official_validator)
            if args.run_official_validator or args.require_official_validator
            else {"status": "not-requested", "skills": {}}
        )
        plugin = json.loads((root / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        version = (root / "VERSION").read_text(encoding="utf-8").strip().split()[0]
        default_name = f"{plugin['name']}-{version}.zip"
        output = Path(args.output).resolve() if args.output else root / "dist" / default_name
        with tempfile.TemporaryDirectory(prefix="plugin-build-") as temporary:
            stage = Path(temporary) / "stage"
            stage.mkdir()
            copy_to_stage(root, stage)
            generate_metadata(stage)
            validation = validate_stage(stage)
            build_zip(stage, output)
        result = {
            "schema_version": 2,
            "ok": True,
            "root": str(root),
            "output": str(output),
            "sha256": sha256(output),
            "size_bytes": output.stat().st_size,
            "official_validator": official,
            "tests_run": args.run_tests,
            "package_checks": len(validation.get("checks", [])),
            "source_tree_mutated": False,
        }
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "ok": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
