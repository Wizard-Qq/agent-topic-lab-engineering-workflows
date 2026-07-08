#!/usr/bin/env python3
"""Plan or create a governed project under Projects/; dry-run by default."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from workspace_common import asset_root, copy_plan, discover_workspace, validate_project_name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--name", required=True)
    parser.add_argument("--with-agents", action="store_true", help="Include a project-specific AGENTS.md placeholder")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-project-path", help="Required on execute; exact absolute project path")
    args = parser.parse_args()

    staged: Path | None = None
    try:
        workspace = discover_workspace(Path(args.workspace))
        name = validate_project_name(args.name)
        projects = workspace / "Projects"
        project = (projects / name).resolve()
        try:
            project.relative_to(projects.resolve())
        except ValueError as exc:
            raise RuntimeError("Project path escapes the Projects directory") from exc
        if project.exists():
            raise RuntimeError(f"Project already exists: {project}")

        template = asset_root() / "project-template"
        files = copy_plan(template, project)
        if not args.with_agents:
            files = [(src, dst) for src, dst in files if src.name != "AGENTS.md"]

        result = {
            "schema_version": 1,
            "workspace_root": str(workspace),
            "project_name": name,
            "project_path": str(project),
            "inherits_root_agents": not args.with_agents,
            "files_to_create": [str(dst) for _, dst in files],
            "dry_run": not args.execute,
            "created": False,
        }

        if args.execute:
            if args.confirm_project_path != str(project):
                raise RuntimeError("--confirm-project-path must exactly match the absolute project path")
            projects.mkdir(parents=True, exist_ok=True)
            staged = Path(tempfile.mkdtemp(prefix=f".{name}.stage.", dir=str(projects)))
            for src, final_dst in files:
                rel = final_dst.relative_to(project)
                dst = staged / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
            os.replace(staged, project)
            staged = None
            result["dry_run"] = False
            result["created"] = True

        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        if staged is not None and staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
