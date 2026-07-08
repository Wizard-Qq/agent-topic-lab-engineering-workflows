#!/usr/bin/env python3
"""Classify changed paths and emit a deterministic validation plan."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

from inspect_project import parse_package_manager


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def repo_root(path: Path) -> Path:
    proc = run_git(path, "rev-parse", "--show-toplevel")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "Not a Git repository")
    return Path(proc.stdout.strip()).resolve()


def status_paths(root: Path) -> list[str]:
    proc = run_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "Cannot inspect Git status")
    items = proc.stdout.split("\0")
    paths: list[str] = []
    index = 0
    while index < len(items):
        item = items[index]
        if not item:
            index += 1
            continue
        code = item[:2]
        payload = item[3:]
        if code[0] in {"R", "C"} or code[1] in {"R", "C"}:
            if index + 1 < len(items):
                paths.append(items[index + 1])
                index += 1
        paths.append(payload)
        index += 1
    return sorted(set(path.replace("\\", "/") for path in paths if path))


def classify(path: str) -> set[str]:
    normalized = path.replace("\\", "/")
    lower = normalized.lower()
    categories: set[str] = set()

    if (
        lower.endswith((".md", ".rst"))
        or lower.startswith("docs/")
        or Path(lower).name in {"readme", "readme.md", "changelog.md"}
    ):
        categories.add("documentation")

    if lower.startswith("frontend/"):
        categories.add("frontend")

    if lower.startswith("backend/app/api/") or lower.startswith("backend/app/models/"):
        categories.add("backend-api")

    if lower.startswith("backend/app/agent/"):
        categories.add("backend-agent")

    if lower.startswith("backend/") and not ({"backend-api", "backend-agent"} & categories):
        categories.add("backend")

    if lower == "backend":
        categories.add("submodule-pointer")

    if lower.startswith(".github/workflows/") or "ci" in Path(lower).parts:
        categories.add("ci")

    if Path(lower).name.startswith("dockerfile") or "compose" in Path(lower).name:
        categories.add("container")

    if (
        "config" in Path(lower).name
        or lower.endswith((".env.example", ".toml", ".ini"))
        or lower.startswith("backend/app/core/")
    ):
        categories.add("configuration")

    if lower.startswith("backend/libs/experts/default/"):
        categories.add("expert-content")

    if lower.startswith("backend/libs/moderator_modes/default/"):
        categories.add("moderator-content")

    if not categories:
        categories.add("other")
    return categories


def command(cwd: str, argv: list[str], reason: str, required: bool = True) -> dict[str, Any]:
    return {"cwd": cwd, "argv": argv, "reason": reason, "required": required}


def manager_command(manager: str, script: str) -> list[str]:
    if manager == "npm":
        return ["npm", "run", script]
    if manager == "pnpm":
        return ["pnpm", script]
    if manager == "yarn":
        return ["yarn", script]
    if manager == "bun":
        return ["bun", "run", script]
    raise ValueError(f"Unsupported package manager: {manager}")


def make_plan(root: Path, paths: list[str]) -> dict[str, Any]:
    workflows_dir = root / ".github" / "workflows"
    workflows = (
        sorted(
            path
            for path in workflows_dir.iterdir()
            if path.is_file() and path.suffix.lower() in {".yml", ".yaml"}
        )
        if workflows_dir.is_dir()
        else []
    )
    package = parse_package_manager(root / "frontend", workflows)

    path_categories = {path: sorted(classify(path)) for path in paths}
    categories = sorted({item for values in path_categories.values() for item in values})

    commands: list[dict[str, Any]] = [
        command(".", ["git", "diff", "--check"], "universal whitespace validation")
    ]
    notes: list[str] = []

    if "frontend" in categories:
        if package["status"] != "selected" or not package["selected"]:
            notes.append("Frontend package manager is unresolved; do not guess.")
        else:
            selected = package["selected"]
            scripts = package["scripts"]
            ordered_candidates = [
                (["test", "test:unit"], "focused or configured frontend tests"),
                (["lint"], "frontend lint"),
                (["format:check", "format-check", "prettier:check"], "frontend format check"),
                (["typecheck", "type-check", "check-types"], "frontend type check"),
                (["build"], "frontend production build"),
            ]
            for names, reason in ordered_candidates:
                script = next((name for name in names if name in scripts), None)
                if script:
                    commands.append(command("frontend", manager_command(selected, script), reason))
                else:
                    notes.append(f"No supported script found for {reason}.")

    backend_categories = {"backend", "backend-api", "backend-agent", "expert-content", "moderator-content"}
    if backend_categories.intersection(categories):
        backend = root / "backend"
        if (backend / "tests").exists() or (backend / "pyproject.toml").exists():
            commands.append(
                command(
                    "backend",
                    ["python", "-m", "pytest", "-q", "-m", "not integration"],
                    "backend non-integration test suite",
                )
            )
        else:
            notes.append("Backend test layout was not detected; consult backend documentation.")

        pyproject = backend / "pyproject.toml"
        if pyproject.is_file():
            text = pyproject.read_text(encoding="utf-8", errors="replace").lower()
            if "ruff" in text:
                commands.append(command("backend", ["ruff", "check", "."], "backend lint"))
                commands.append(command("backend", ["ruff", "format", "--check", "."], "backend format check"))

    if "backend-agent" in categories:
        notes.append(
            "Run real Agent SDK integration tests only when the changed path reaches that boundary and cost/remote-state consequences are authorized."
        )

    if "ci" in categories:
        notes.append("Inspect every .yml and .yaml workflow plus referenced reusable workflows and scripts.")

    if "container" in categories:
        notes.append("Use the repository-documented Docker context; do not publish images without authorization.")

    if {"backend-api", "frontend"}.issubset(categories):
        notes.append("Treat as a cross-layer contract change and test compatibility edge cases.")

    return {
        "schema_version": 1,
        "repository_root": str(root),
        "paths": paths,
        "path_categories": path_categories,
        "categories": categories,
        "frontend_package_manager": package,
        "commands": commands,
        "notes": notes,
        "network_read_required": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--path", action="append", default=[], help="Changed path; may be repeated")
    args = parser.parse_args()

    try:
        root = repo_root(Path(args.repo))
        paths = sorted(set(args.path or status_paths(root)))
        result = make_plan(root, paths)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if "frontend" in result["categories"] and result["frontend_package_manager"]["status"] != "selected":
            return 3
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
