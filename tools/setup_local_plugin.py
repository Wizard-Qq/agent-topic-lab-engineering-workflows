#!/usr/bin/env python3
"""Stage a local Codex plugin source and merge a marketplace entry; dry-run by default."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import uuid
from typing import Any


def ignored(_directory: str, names: list[str]) -> set[str]:
    return {
        name
        for name in names
        if name in {"dist", "__pycache__", ".git"} or name.endswith((".pyc", ".pyo"))
    }



def validate_source_tree(source: Path) -> None:
    excluded = {"dist", "__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".venv", "venv", "htmlcov", ".idea", ".vscode"}
    forbidden_names = {".env", "id_rsa", "id_ed25519", "credentials.json", "service-account.json"}
    forbidden_suffixes = {".key", ".p12", ".pfx"}
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if any(part in excluded for part in relative.parts):
            continue
        if path.is_symlink():
            raise RuntimeError(f"symbolic links are not allowed in staged plugin sources: {relative.as_posix()}")
        name = relative.name.lower()
        if (
            name in forbidden_names
            or relative.suffix.lower() in forbidden_suffixes
            or (name.startswith(".env.") and name not in {".env.example", ".env.template", ".env.sample"})
        ):
            raise RuntimeError(f"sensitive local file is not allowed in staged plugin sources: {relative.as_posix()}")
        if not path.is_dir() and not path.is_file():
            raise RuntimeError(f"non-regular source entry is not allowed: {relative.as_posix()}")

def load_marketplace(path: Path, name: str) -> dict[str, Any]:
    if not path.exists():
        return {"name": name, "interface": {"displayName": name}, "plugins": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("plugins", []), list):
        raise RuntimeError("Existing marketplace.json has an unsupported structure")
    return data


def relative_inside(root: Path, target: Path) -> str:
    root = root.resolve()
    target = target.resolve()
    try:
        rel = target.relative_to(root)
    except ValueError as exc:
        raise RuntimeError("Plugin source must remain inside the marketplace root") from exc
    return "./" + rel.as_posix()


def is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=".")
    parser.add_argument("--scope", choices=["repo", "personal"], required=True)
    parser.add_argument("--root", help="Repository root for repo scope; home directory for personal scope")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--replace-source", action="store_true")
    parser.add_argument("--confirm-plugin-name")
    args = parser.parse_args()

    staged_temp: Path | None = None
    marketplace_temp: Path | None = None
    plugin_backup: Path | None = None
    marketplace_backup: Path | None = None
    new_source_installed = False
    try:
        source = Path(args.source).resolve()
        validate_source_tree(source)
        manifest_path = source / ".codex-plugin" / "plugin.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        plugin_name = str(manifest["name"])

        base = Path(args.root).expanduser().resolve() if args.root else (
            Path.cwd().resolve() if args.scope == "repo" else Path.home().resolve()
        )
        if args.scope == "repo":
            plugin_dir = base / "plugins" / plugin_name
            marketplace_path = base / ".agents" / "plugins" / "marketplace.json"
            marketplace_name = "local-repo"
        else:
            plugin_dir = base / ".codex" / "plugins" / plugin_name
            marketplace_path = base / ".agents" / "plugins" / "marketplace.json"
            marketplace_name = "local-personal"

        source_equals_destination = source == plugin_dir.resolve()
        if not source_equals_destination and is_inside(plugin_dir, source):
            raise RuntimeError("Destination is inside the source tree; copying would recurse")
        if not source_equals_destination and is_inside(source, plugin_dir):
            raise RuntimeError("Source is inside the destination tree; choose a separate staging root")

        source_path = relative_inside(base, plugin_dir)
        marketplace = load_marketplace(marketplace_path, marketplace_name)
        entry = {
            "name": plugin_name,
            "source": {"source": "local", "path": source_path},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": manifest.get("interface", {}).get("category", "Developer Tools"),
        }
        plugins = [item for item in marketplace.get("plugins", []) if item.get("name") != plugin_name]
        plugins.append(entry)
        marketplace["plugins"] = plugins

        plan = {
            "schema_version": 1,
            "plugin": plugin_name,
            "version": manifest.get("version"),
            "scope": args.scope,
            "marketplace_root": str(base),
            "source": str(source),
            "staged_plugin_dir": str(plugin_dir),
            "source_already_staged": source_equals_destination,
            "marketplace_path": str(marketplace_path),
            "marketplace_entry": entry,
            "dry_run": not args.execute,
            "source_copied": False,
            "marketplace_updated": False,
            "codex_install_performed": False,
            "next_step": "Restart Codex, open the plugin browser, select the marketplace, and install the plugin.",
        }

        if args.execute:
            if args.confirm_plugin_name != plugin_name:
                raise RuntimeError("--confirm-plugin-name must exactly match the plugin name")
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            plugin_dir.parent.mkdir(parents=True, exist_ok=True)
            marketplace_path.parent.mkdir(parents=True, exist_ok=True)

            if not source_equals_destination:
                staged_temp = plugin_dir.with_name(f".{plugin_dir.name}.stage.{uuid.uuid4().hex}")
                shutil.copytree(source, staged_temp, ignore=ignored)

            marketplace_temp = marketplace_path.with_name(f".marketplace.json.stage.{uuid.uuid4().hex}")
            marketplace_temp.write_text(
                json.dumps(marketplace, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

            if plugin_dir.exists() and not source_equals_destination:
                if not args.replace_source:
                    raise RuntimeError("Staged plugin source already exists; use --replace-source after review")
                plugin_backup = plugin_dir.with_name(f"{plugin_dir.name}.backup.{timestamp}")
                plugin_dir.rename(plugin_backup)
                plan["source_backup"] = str(plugin_backup)

            if marketplace_path.exists():
                marketplace_backup = marketplace_path.with_name(f"marketplace.json.backup.{timestamp}")
                shutil.copy2(marketplace_path, marketplace_backup)
                plan["marketplace_backup"] = str(marketplace_backup)

            if staged_temp is not None:
                staged_temp.rename(plugin_dir)
                staged_temp = None
                plan["source_copied"] = True
                new_source_installed = True
            os.replace(marketplace_temp, marketplace_path)
            marketplace_temp = None
            plan["dry_run"] = False
            plan["marketplace_updated"] = True

        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        # Best-effort rollback when source replacement completed but marketplace update failed.
        if new_source_installed and plugin_dir.exists():
            shutil.rmtree(plugin_dir, ignore_errors=True)
        if plugin_backup is not None and plugin_backup.exists() and not plugin_dir.exists():
            plugin_backup.rename(plugin_dir)
        if marketplace_backup is not None and marketplace_backup.exists() and not marketplace_path.exists():
            shutil.copy2(marketplace_backup, marketplace_path)
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    finally:
        if staged_temp is not None and staged_temp.exists():
            shutil.rmtree(staged_temp, ignore_errors=True)
        if marketplace_temp is not None and marketplace_temp.exists():
            marketplace_temp.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
