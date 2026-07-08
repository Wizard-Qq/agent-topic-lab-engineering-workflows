#!/usr/bin/env python3
"""Plan or initialize a governed workspace; dry-run by default."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any

from workspace_common import (
    MANAGED_INDEX_END,
    MANAGED_INDEX_START,
    MANAGED_RECENT_END,
    MANAGED_RECENT_START,
    asset_root,
    atomic_replace_many,
    build_index,
    build_recent,
    copy_plan,
    count_records,
    iso_now,
    read_json,
    contains_sensitive_material,
    contains_reserved_marker,
    record_events_from_summary,
    replace_managed_section,
    snapshot,
)

def profile_record_id(profile: dict[str, Any]) -> str:
    raw = str(profile.get("profile_id", "profile")).strip().upper()
    slug = "".join(ch if ch.isascii() and ch.isalnum() else "-" for ch in raw)
    slug = "-".join(part for part in slug.split("-") if part)
    if not slug:
        slug = "PROFILE-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8].upper()
    return f"F-PROFILE-{slug}"


def profile_block(profile: dict[str, Any], record_id: str) -> str:
    facts = profile.get("facts", {})
    name = " ".join(str(facts.get("name", "")).split())
    role = " ".join(str(facts.get("role", "")).split())
    background = facts.get("interdisciplinary_background", [])
    if not name:
        raise RuntimeError("Profile is missing facts.name")
    background_items = [" ".join(str(item).split()) for item in background] if isinstance(background, list) else []
    combined = "\n".join([name, role, *background_items])
    if contains_sensitive_material(combined):
        raise RuntimeError("Profile appears to contain a credential or private key")
    if contains_reserved_marker(combined):
        raise RuntimeError("Profile contains reserved MEMORY marker syntax")
    lines = [
        f"<!-- record:{record_id} -->",
        f"## {record_id} — User profile",
        "- Source: explicit user-provided profile",
        "- Confidence: confirmed",
        "",
        "### Fact",
        f"- Name: {name}",
    ]
    if role:
        lines.append(f"- Role: {role}")
    if background_items:
        lines.append("- Interdisciplinary background: " + ", ".join(background_items))
    lines.append(f"<!-- /record:{record_id} -->")
    return "\n".join(lines)


def resolve_profile(value: str | None) -> Path | None:
    if not value:
        return None
    candidate = Path(value).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    named = asset_root() / "profiles" / f"{value}.json"
    if named.is_file():
        return named
    raise RuntimeError(f"Profile not found: {value}")


def append_block(text: str, block: str) -> str:
    return text.rstrip() + "\n\n" + block.rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--profile", help="Profile id such as eirwyn-sheen, or a JSON file")
    parser.add_argument("--merge-missing", action="store_true", help="Create absent template files in an existing root and synchronize the managed index")
    parser.add_argument("--append-profile", action="store_true", help="Allow appending the profile fact to an existing facts file")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-root", help="Required on execute; exact absolute root path")
    args = parser.parse_args()

    created_paths: list[Path] = []
    staged_root: Path | None = None
    try:
        root = Path(args.root).expanduser().resolve()
        template = asset_root() / "workspace-template"
        profile_path = resolve_profile(args.profile)
        profile = read_json(profile_path) if profile_path else None

        root_exists = root.exists()
        if root_exists and not root.is_dir():
            raise RuntimeError("Workspace root exists and is not a directory")
        existing_entries = list(root.iterdir()) if root_exists else []
        if existing_entries and not args.merge_missing:
            raise RuntimeError("Workspace root is non-empty; use --merge-missing to create only absent files")

        template_pairs = copy_plan(template, root)
        template_content = {dst: src.read_text(encoding="utf-8") for src, dst in template_pairs}
        current_content: dict[Path, str] = {}
        for _, dst in template_pairs:
            if dst.exists():
                current_content[dst] = dst.read_text(encoding="utf-8")
            else:
                current_content[dst] = template_content[dst]

        facts_path = root / "MEMORY" / "事实.md"
        summary_path = root / "MEMORY" / "MEMORY.md"
        decision_path = root / "MEMORY" / "决策点.md"
        todo_path = root / "MEMORY" / "待办.md"
        profile_added = False
        active_profile_id = profile_record_id(profile) if profile else None

        if profile:
            facts = current_content[facts_path]
            if f"record:{active_profile_id}" not in facts:
                if facts_path.exists() and not args.append_profile:
                    raise RuntimeError(
                        "Facts file already exists; use --append-profile after reviewing the profile record"
                    )
                current_content[facts_path] = append_block(facts, profile_block(profile, active_profile_id))
                profile_added = True

        # Keep the managed index consistent only when initialization or repair changes memory.
        memory_paths = {facts_path, summary_path, decision_path, todo_path}
        memory_missing = any(not path.exists() for path in memory_paths)
        timestamp = iso_now()
        summary = current_content[summary_path]
        if memory_missing or profile_added:
            summary = replace_managed_section(
            summary,
            MANAGED_INDEX_START,
            MANAGED_INDEX_END,
                build_index(
                    count_records(current_content[decision_path], "D-"),
                    count_records(current_content[todo_path], "T-"),
                    count_records(current_content[facts_path], "F-"),
                    timestamp,
                ),
            )
            if profile_added:
                events = record_events_from_summary(summary)
                events.append(f"- {timestamp} — added {active_profile_id}: User profile")
                summary = replace_managed_section(
                    summary,
                    MANAGED_RECENT_START,
                    MANAGED_RECENT_END,
                    build_recent(events),
                )
            current_content[summary_path] = summary

        files_to_create = [dst for _, dst in template_pairs if not dst.exists()]
        files_to_modify = [
            dst for _, dst in template_pairs if dst.exists() and current_content[dst] != dst.read_text(encoding="utf-8")
        ]
        result = {
            "schema_version": 1,
            "workspace_root": str(root),
            "root_exists": root_exists,
            "merge_missing": args.merge_missing,
            "profile": str(profile_path) if profile_path else None,
            "profile_added": profile_added,
            "files_to_create": [str(path) for path in files_to_create],
            "files_to_modify": [str(path) for path in files_to_modify],
            "dry_run": not args.execute,
            "created": [],
            "modified": [],
            "read_back_verified": False,
        }

        if args.execute:
            if args.confirm_root != str(root):
                raise RuntimeError("--confirm-root must exactly match the absolute workspace root")

            if not root_exists:
                root.parent.mkdir(parents=True, exist_ok=True)
                staged_root = Path(tempfile.mkdtemp(prefix=f".{root.name}.stage.", dir=str(root.parent)))
                for _, final_dst in template_pairs:
                    rel = final_dst.relative_to(root)
                    dst = staged_root / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_text(current_content[final_dst], encoding="utf-8", newline="\n")
                os.replace(staged_root, root)
                staged_root = None
                result["created"] = [str(root / dst.relative_to(root)) for _, dst in template_pairs]
            else:
                for path in files_to_create:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("x", encoding="utf-8", newline="\n") as handle:
                        handle.write(current_content[path])
                    created_paths.append(path)
                if files_to_modify:
                    changes = {path: current_content[path] for path in files_to_modify}
                    expected = {path: snapshot(path) for path in files_to_modify}
                    atomic_replace_many(changes, expected)
                result["created"] = [str(path) for path in created_paths]
                result["modified"] = [str(path) for path in files_to_modify]

            for _, final_dst in template_pairs:
                actual_path = root / final_dst.relative_to(root)
                if actual_path.read_text(encoding="utf-8") != current_content[final_dst]:
                    raise RuntimeError(f"Read-back verification failed: {actual_path}")
            result["dry_run"] = False
            result["read_back_verified"] = True

        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        for path in reversed(created_paths):
            path.unlink(missing_ok=True)
        if staged_root is not None and staged_root.exists():
            shutil.rmtree(staged_root, ignore_errors=True)
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
