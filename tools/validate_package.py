#!/usr/bin/env python3
"""Validate plugin structure, skill metadata, references, scripts, evals, and checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata
from typing import Any


NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESOURCE_RE = re.compile(r"`((?:references|scripts|assets)/[^`\s]+)`")

EXCLUDED_PARTS = {"dist", "__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".venv", "venv", "htmlcov", ".idea", ".vscode"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo"}
RELEASE_METADATA = {"MANIFEST.json", "SHA256SUMS"}
FORBIDDEN_RELEASE_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json", "service-account.json"}
FORBIDDEN_RELEASE_SUFFIXES = {".key", ".p12", ".pfx"}


def is_excluded(relative: Path) -> bool:
    return any(part in EXCLUDED_PARTS for part in relative.parts)


def forbidden_release_path(relative: Path) -> bool:
    name = relative.name.lower()
    if name in FORBIDDEN_RELEASE_NAMES or relative.suffix.lower() in FORBIDDEN_RELEASE_SUFFIXES:
        return True
    if name.startswith(".env.") and name not in {".env.example", ".env.template", ".env.sample"}:
        return True
    return False


def canonical_payload_files(root: Path) -> list[Path]:
    result: list[Path] = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if is_excluded(relative):
            continue
        if path.is_symlink():
            raise ValueError(f"symbolic links are not allowed in package payloads: {relative.as_posix()}")
        if forbidden_release_path(relative):
            raise ValueError(f"sensitive local file is not allowed in package payloads: {relative.as_posix()}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"non-regular filesystem entry is not allowed: {relative.as_posix()}")
        if path.suffix in EXCLUDED_SUFFIXES or relative.as_posix() in RELEASE_METADATA:
            continue
        result.append(path)
    return sorted(result, key=lambda item: item.relative_to(root).as_posix())


def safe_relative(value: str) -> bool:
    path = Path(value)
    return bool(value) and not path.is_absolute() and ".." not in path.parts and "\\" not in value

EXPECTED_SKILLS = {
    "code-contribution",
    "git-commit-conventions",
    "workspace-governance",
    "harness-loop-engineering",
    "reproducible-project-scaffolding",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise ValueError("Missing opening YAML frontmatter delimiter")
    try:
        end = lines.index("---", 1)
    except ValueError as exc:
        raise ValueError("Missing closing YAML frontmatter delimiter") from exc

    data: dict[str, Any] = {}
    current_map: dict[str, Any] | None = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("  ") and current_map is not None:
            key, value = line.strip().split(":", 1)
            value = re.split(r"\s+#", value.strip(), maxsplit=1)[0].strip()
            current_map[key.strip()] = value.strip('"').strip("'")
            continue
        if ":" not in line:
            raise ValueError(f"Unsupported frontmatter line: {line}")
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
            quoted = (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'"))
            if not quoted and re.search(r":\s", value):
                raise ValueError(f"Unquoted YAML scalar contains colon-space: {line}")
            if value.startswith(('"', "'")) and not quoted:
                raise ValueError(f"Unterminated quoted YAML scalar: {line}")
            data[key] = value[1:-1] if quoted else value
            current_map = None
        else:
            data[key] = {}
            current_map = data[key]
    return data, "\n".join(lines[end + 1 :])


def validate(root: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []

    def record(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            errors.append(f"{name}: {detail}")

    plugin_path = root / ".codex-plugin" / "plugin.json"
    record("plugin_manifest_exists", plugin_path.is_file(), str(plugin_path))
    plugin: dict[str, Any] = {}
    if plugin_path.is_file():
        try:
            plugin = json.loads(plugin_path.read_text(encoding="utf-8"))
            record("plugin_manifest_json", True)
        except json.JSONDecodeError as exc:
            record("plugin_manifest_json", False, str(exc))

    version_path = root / "VERSION"
    version = (
        version_path.read_text(encoding="utf-8").strip().split()[0]
        if version_path.is_file()
        else ""
    )
    record("version_file", bool(version), version)
    if plugin:
        record("plugin_name", bool(NAME_RE.fullmatch(str(plugin.get("name", "")))), str(plugin.get("name")))
        record("plugin_version_match", plugin.get("version") == version, f"{plugin.get('version')} vs {version}")
        skills_pointer = plugin.get("skills")
        record("plugin_skills_pointer", skills_pointer == "./skills/", str(skills_pointer))

    skills_dir = root / "skills"
    skill_dirs = sorted(path for path in skills_dir.iterdir() if path.is_dir()) if skills_dir.is_dir() else []
    record("expected_skills_present", {path.name for path in skill_dirs} == EXPECTED_SKILLS, ", ".join(path.name for path in skill_dirs))

    for skill_dir in skill_dirs:
        skill_file = skill_dir / "SKILL.md"
        record(f"{skill_dir.name}:skill_file", skill_file.is_file(), str(skill_file))
        if not skill_file.is_file():
            continue
        try:
            frontmatter, body = parse_frontmatter(skill_file)
        except Exception as exc:
            record(f"{skill_dir.name}:frontmatter", False, str(exc))
            continue

        name = str(frontmatter.get("name", ""))
        description = str(frontmatter.get("description", ""))
        compatibility = str(frontmatter.get("compatibility", ""))
        record(f"{skill_dir.name}:name_matches", name == skill_dir.name, name)
        record(f"{skill_dir.name}:name_valid", bool(NAME_RE.fullmatch(name)) and len(name) <= 64, name)
        record(
            f"{skill_dir.name}:description_valid",
            0 < len(description) <= 1024,
            f"{len(description)} characters",
        )
        record(
            f"{skill_dir.name}:compatibility_valid",
            len(compatibility) <= 500,
            f"{len(compatibility)} characters",
        )
        record(f"{skill_dir.name}:license", frontmatter.get("license") == "MIT", str(frontmatter.get("license")))
        metadata = frontmatter.get("metadata", {})
        record(
            f"{skill_dir.name}:metadata_version",
            isinstance(metadata, dict) and metadata.get("version") == version,
            str(metadata),
        )

        line_count = len(skill_file.read_text(encoding="utf-8").splitlines())
        record(f"{skill_dir.name}:line_budget", line_count < 500, f"{line_count} lines")
        record(
            f"{skill_dir.name}:openai_metadata",
            (skill_dir / "agents" / "openai.yaml").is_file(),
            "agents/openai.yaml",
        )
        eval_path = skill_dir / "evals" / "evals.json"
        record(f"{skill_dir.name}:evals_exists", eval_path.is_file(), str(eval_path))
        if eval_path.is_file():
            try:
                eval_data = json.loads(eval_path.read_text(encoding="utf-8"))
                evals = eval_data.get("evals", [])
                record(f"{skill_dir.name}:evals_skill_name", eval_data.get("skill_name") == name, str(eval_data.get("skill_name")))
                record(f"{skill_dir.name}:eval_count", isinstance(evals, list) and len(evals) >= 8, str(len(evals) if isinstance(evals, list) else "invalid"))
                ids = [item.get("id") for item in evals if isinstance(item, dict)]
                record(f"{skill_dir.name}:eval_ids_unique", len(ids) == len(set(ids)), str(ids))
            except Exception as exc:
                record(f"{skill_dir.name}:evals_json", False, str(exc))

        for resource in sorted(set(RESOURCE_RE.findall(body))):
            target = skill_dir / resource.rstrip("/")
            exists = target.is_dir() if resource.endswith("/") else target.is_file()
            record(f"{skill_dir.name}:resource:{resource}", exists, str(target))

        text = skill_file.read_text(encoding="utf-8")
        safety_index = text.find("System, platform, safety")
        user_index = text.find("Explicit user requirements")
        record(
            f"{skill_dir.name}:safety_precedence",
            safety_index != -1 and user_index != -1 and safety_index < user_index,
            f"safety={safety_index}, user={user_index}",
        )

    harness_skill = root / "skills" / "harness-loop-engineering"
    if harness_skill.is_dir():
        for rel in [
            "scripts/plan_harness.py",
            "scripts/mcp_orchestrator.py",
            "scripts/loop_runner.py",
            "scripts/analyze_episodes.py",
            "scripts/candidate_runner.py",
            "scripts/evaluation_runner.py",
            "scripts/promotion_gate.py",
            "scripts/project_mcp_server.py",
            "references/harness-contract.md",
            "references/mcp-orchestration.md",
            "references/loop-and-promotion.md",
        ]:
            record(f"harness_resource:{rel}", (harness_skill / rel).is_file(), rel)

    scaffold_skill = root / "skills" / "reproducible-project-scaffolding"
    if scaffold_skill.is_dir():
        for rel in [
            "scripts/scaffold_project.py",
            "scripts/environment_manager.py",
            "scripts/provenance_run.py",
            "scripts/reproducibility_gate.py",
            "references/environment-strategy.md",
            "references/bioinformatics-profile.md",
            "references/github-release-and-supply-chain.md",
        ]:
            record(f"scaffold_resource:{rel}", (scaffold_skill / rel).is_file(), rel)

    workspace_skill = root / "skills" / "workspace-governance"
    if workspace_skill.is_dir():
        required_assets = [
            "assets/workspace-template/AGENTS.md",
            "assets/workspace-template/MEMORY/MEMORY.md",
            "assets/workspace-template/MEMORY/决策点.md",
            "assets/workspace-template/MEMORY/待办.md",
            "assets/workspace-template/MEMORY/事实.md",
            "assets/project-template/MEMORY/MEMORY.md",
            "assets/profiles/eirwyn-sheen.json",
        ]
        for rel in required_assets:
            record(f"workspace_asset:{rel}", (workspace_skill / rel).is_file(), rel)
        profile_path = workspace_skill / "assets" / "profiles" / "eirwyn-sheen.json"
        if profile_path.is_file():
            try:
                profile = json.loads(profile_path.read_text(encoding="utf-8"))
                record("workspace_profile_name", profile.get("facts", {}).get("name") == "Eirwyn Sheen", str(profile.get("facts", {})))
                record("workspace_profile_confirmation_mode", profile.get("workflow_defaults", {}).get("complex_task_mode") == "prd_then_confirm", str(profile.get("workflow_defaults", {})))
            except Exception as exc:
                record("workspace_profile_json", False, str(exc))

    git_skill = root / "skills" / "git-commit-conventions" / "SKILL.md"
    if git_skill.is_file():
        text = git_skill.read_text(encoding="utf-8")
        level3 = re.search(r"^\| 3 \|.*$", text, re.MULTILINE)
        level4 = re.search(r"^\| 4 \|.*$", text, re.MULTILINE)
        record(
            "remote_deletion_level4_only",
            bool(level3 and level4)
            and "delete" not in level3.group(0).lower()
            and "delete" in level4.group(0).lower(),
            f"level3={level3.group(0) if level3 else None}; level4={level4.group(0) if level4 else None}",
        )

    for rel in [
        ".github/workflows/ci.yml",
        ".github/workflows/release-pr.yml",
        ".github/workflows/publish.yml",
        "release-please-config.json",
        ".release-please-manifest.json",
        "docs/RESEARCH-SOURCES.md",
        "docs/HARNESS-LOOP-ARCHITECTURE.md",
        "docs/MCP-ORCHESTRATION.md",
        "docs/REPRODUCIBILITY.md",
        "docs/RELEASE-AUTOMATION.md",
    ]:
        record(f"release_resource:{rel}", (root / rel).is_file(), rel)

    workflow_uses: list[tuple[str, str]] = []
    for workflow in sorted((root / ".github" / "workflows").glob("*.y*ml")) if (root / ".github" / "workflows").is_dir() else []:
        for match in re.finditer(r"^\s*-\s+uses:\s+([^\s#]+)", workflow.read_text(encoding="utf-8", errors="replace"), re.MULTILINE):
            target = match.group(1)
            if not target.startswith("./"):
                workflow_uses.append((workflow.relative_to(root).as_posix(), target))
    unpinned_actions = [f"{path}: {target}" for path, target in workflow_uses if not re.search(r"@[0-9a-f]{40}$", target)]
    record("github_actions_pinned_to_full_sha", not unpinned_actions, str(unpinned_actions))

    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink() or not path.is_file() or is_excluded(relative):
            continue
        data = path.read_bytes()
        record(f"text_nul:{relative}", b"\x00" not in data, "NUL byte check")
        if path.suffix in {".md", ".py", ".json", ".yaml", ".yml", ".txt"} or path.name in {
            "VERSION",
            "LICENSE",
            "SHA256SUMS",
        }:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as exc:
                record(f"utf8:{relative}", False, str(exc))
                continue
            trailing = [i + 1 for i, line in enumerate(text.splitlines()) if line.rstrip() != line]
            record(f"trailing_whitespace:{relative}", not trailing, str(trailing[:10]))
            if path.suffix == ".py":
                try:
                    compile(text, str(path), "exec")
                    record(f"python_syntax:{relative}", True)
                except SyntaxError as exc:
                    record(f"python_syntax:{relative}", False, str(exc))

    markdown = "\n".join(
        path.read_text(encoding="utf-8")
        for path in root.rglob("*.md")
        if not is_excluded(path.relative_to(root))
    )
    record("no_bare_force_push", re.search(r"git\s+push\s+--force(?:\s|$)", markdown) is None, "bare --force")
    record("no_real_noreply_identity", "users.noreply.github.com" not in markdown, "identity scan")

    payload_paths = canonical_payload_files(root)
    payload_rel = [path.relative_to(root).as_posix() for path in payload_paths]
    normalized_payload = [unicodedata.normalize("NFC", value) for value in payload_rel]
    record("canonical_paths_unique", len(normalized_payload) == len(set(normalized_payload)), str(normalized_payload))

    manifest_file = root / "MANIFEST.json"
    manifest_entries: dict[str, dict[str, Any]] = {}
    if manifest_file.is_file():
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            record("manifest_schema_version", manifest.get("schema_version") == 2, str(manifest.get("schema_version")))
            record("manifest_package", manifest.get("package") == plugin.get("name"), str(manifest.get("package")))
            record("manifest_version", manifest.get("version") == version, str(manifest.get("version")))
            record("manifest_hash_algorithm", manifest.get("hash_algorithm") == "sha256", str(manifest.get("hash_algorithm")))
            entries = manifest.get("files")
            record("manifest_files_array", isinstance(entries, list), str(type(entries)))
            if isinstance(entries, list):
                duplicate_paths: list[str] = []
                for entry in entries:
                    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                        record("manifest_entry_shape", False, str(entry))
                        continue
                    relative = entry["path"]
                    if relative in manifest_entries:
                        duplicate_paths.append(relative)
                    manifest_entries[relative] = entry
                    record(f"manifest_safe_path:{relative}", safe_relative(relative), relative)
                record("manifest_duplicate_paths", not duplicate_paths, str(duplicate_paths))
                record("manifest_exact_file_set", set(manifest_entries) == set(payload_rel), str({"missing": sorted(set(payload_rel)-set(manifest_entries)), "extra": sorted(set(manifest_entries)-set(payload_rel))}))
                for path in payload_paths:
                    relative = path.relative_to(root).as_posix()
                    entry = manifest_entries.get(relative, {})
                    record(f"manifest_size:{relative}", entry.get("size") == path.stat().st_size, str(entry.get("size")))
                    record(f"manifest_sha256:{relative}", entry.get("sha256") == sha256(path), str(entry.get("sha256")))
        except Exception as exc:
            record("manifest_json_schema", False, str(exc))
    else:
        record("manifest_exists", False, str(manifest_file))

    checksum_file = root / "SHA256SUMS"
    checksum_entries: dict[str, str] = {}
    if checksum_file.is_file():
        malformed: list[str] = []
        duplicates: list[str] = []
        for line in checksum_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            if "  " not in line:
                malformed.append(line)
                continue
            expected, relative = line.split("  ", 1)
            if not re.fullmatch(r"[0-9a-f]{64}", expected) or not safe_relative(relative):
                malformed.append(line)
                continue
            if relative in checksum_entries:
                duplicates.append(relative)
            checksum_entries[relative] = expected
        record("checksums_malformed", not malformed, str(malformed))
        record("checksums_duplicate_paths", not duplicates, str(duplicates))
        expected_checksum_set = set(payload_rel) | {"MANIFEST.json"}
        record("checksums_exact_file_set", set(checksum_entries) == expected_checksum_set, str({"missing": sorted(expected_checksum_set-set(checksum_entries)), "extra": sorted(set(checksum_entries)-expected_checksum_set)}))
        for relative in sorted(expected_checksum_set):
            target = root / relative
            record(f"checksum:{relative}", target.is_file() and checksum_entries.get(relative) == sha256(target), checksum_entries.get(relative, "missing"))
    else:
        record("checksums_exists", False, str(checksum_file))

    return {
        "schema_version": 1,
        "ok": not errors,
        "root": str(root),
        "version": version,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    try:
        result = validate(Path(args.root).resolve())
    except Exception as exc:
        result = {
            "schema_version": 1,
            "ok": False,
            "root": str(Path(args.root).resolve()),
            "errors": [str(exc)],
            "warnings": [],
            "checks": [],
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
