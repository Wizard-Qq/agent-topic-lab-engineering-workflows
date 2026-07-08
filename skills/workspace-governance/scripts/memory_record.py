#!/usr/bin/env python3
"""Plan or atomically update structured workspace memory records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

from workspace_common import (
    MANAGED_INDEX_END,
    MANAGED_INDEX_START,
    MANAGED_RECENT_END,
    MANAGED_RECENT_START,
    RECORD_BLOCK_RE,
    atomic_replace_many,
    behavior_like,
    build_index,
    build_recent,
    contains_sensitive_material,
    contains_reserved_marker,
    count_records,
    iso_now,
    memory_dir,
    record_events_from_summary,
    replace_managed_section,
    safe_record_id,
    snapshot,
)
from validate_workspace import check_memory

FILES = {
    "decision": "决策点.md",
    "todo": "待办.md",
    "fact": "事实.md",
}
PREFIXES = {"decision": "D", "todo": "T", "fact": "F"}


def one_line(value: str, field: str) -> str:
    result = " ".join(value.split())
    if not result:
        raise ValueError(f"{field} must not be empty")
    return result


def append_block(text: str, block: str) -> str:
    return text.rstrip() + "\n\n" + block.rstrip() + "\n"


def decision_block(record_id: str, title: str, text: str, args: argparse.Namespace, timestamp: str) -> str:
    lines = [
        f"<!-- record:{record_id} -->",
        f"## {record_id} — {title}",
        f"- Recorded: {timestamp}",
        f"- Source: {args.source}",
    ]
    if args.reconsider:
        lines.append(f"- Reconsider when: {one_line(args.reconsider, 'reconsider')}" )
    lines.extend(["", "### Decision", text.strip()])
    if args.rationale:
        lines.extend(["", "### Rationale", args.rationale.strip()])
    if args.alternatives:
        lines.extend(["", "### Alternatives considered", args.alternatives.strip()])
    lines.append(f"<!-- /record:{record_id} -->")
    return "\n".join(lines)


def fact_block(record_id: str, title: str, text: str, args: argparse.Namespace, timestamp: str) -> str:
    return "\n".join(
        [
            f"<!-- record:{record_id} -->",
            f"## {record_id} — {title}",
            f"- Recorded: {timestamp}",
            f"- Source: {args.source}",
            f"- Confidence: {args.confidence}",
            "",
            "### Fact",
            text.strip(),
            f"<!-- /record:{record_id} -->",
        ]
    )


def todo_block(record_id: str, title: str, text: str, args: argparse.Namespace, timestamp: str) -> str:
    lines = [
        f"<!-- record:{record_id} -->",
        f"## {record_id} — {title}",
        f"- Added: {timestamp}",
        f"- Source: {args.source}",
    ]
    if args.completion:
        lines.append(f"- Completion criteria: {one_line(args.completion, 'completion')}" )
    lines.extend(["", "### Details", text.strip(), f"<!-- /record:{record_id} -->"])
    return "\n".join(lines)


def update_summary_text(summary: str, replacement: str) -> str:
    pattern = re.compile(
        r"(?ms)(^## Working Summary\s*\n\n).*?(?=^<!-- managed:index:start -->)"
    )
    if not pattern.search(summary):
        raise RuntimeError("MEMORY.md has no valid Working Summary section")
    return pattern.sub(lambda match: match.group(1) + replacement.strip() + "\n\n", summary, count=1)


def record_title(block: str, record_id: str) -> str:
    match = re.search(rf"(?m)^## {re.escape(record_id)} — (.+)$", block)
    return match.group(1).strip() if match else record_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope-root", required=True, help="Workspace root or project root containing MEMORY/")
    parser.add_argument("--kind", required=True, choices=["decision", "todo", "fact", "summary", "resolve"])
    parser.add_argument("--title")
    parser.add_argument("--text")
    parser.add_argument("--source", default="current interaction")
    parser.add_argument("--confidence", default="confirmed", choices=["confirmed", "high", "medium", "low", "estimate"])
    parser.add_argument("--rationale")
    parser.add_argument("--alternatives")
    parser.add_argument("--reconsider")
    parser.add_argument("--completion")
    parser.add_argument("--record-id")
    parser.add_argument("--todo-id", help="Todo ID to resolve")
    parser.add_argument("--max-file-bytes", type=int, default=5_000_000)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-scope", help="Required on execute; exact absolute scope root")
    args = parser.parse_args()

    try:
        scope = Path(args.scope_root).expanduser().resolve()
        directory = memory_dir(scope)
        paths = {
            "summary": directory / "MEMORY.md",
            "decision": directory / "决策点.md",
            "todo": directory / "待办.md",
            "fact": directory / "事实.md",
        }
        oversized = [str(path) for path in paths.values() if path.is_file() and path.stat().st_size > args.max_file_bytes]
        if oversized:
            raise RuntimeError("Memory file exceeds --max-file-bytes: " + ", ".join(oversized))
        integrity = check_memory(scope, args.max_file_bytes)
        if integrity["errors"]:
            raise RuntimeError("Existing MEMORY failed integrity validation: " + " | ".join(integrity["errors"]))
        snaps = {key: snapshot(path) for key, path in paths.items()}
        missing = [str(snap.path) for snap in snaps.values() if not snap.exists]
        if missing:
            raise RuntimeError("Missing memory files: " + ", ".join(missing))

        combined_input = "\n".join(
            value or ""
            for value in (
                args.title,
                args.text,
                args.rationale,
                args.alternatives,
                args.reconsider,
                args.completion,
                args.source,
            )
        )
        if contains_sensitive_material(combined_input):
            raise RuntimeError("Record appears to contain a credential or private key; sensitive material is not recorded")
        if contains_reserved_marker(combined_input):
            raise RuntimeError("Record contains reserved MEMORY marker syntax")

        args.source = one_line(args.source, "source")
        timestamp = iso_now()
        changes = {key: snap.content for key, snap in snaps.items()}
        record_id: str | None = None
        event: str
        warnings: list[str] = []

        if args.kind in FILES:
            if not args.title or args.text is None:
                raise ValueError("--title and --text are required for decision, todo, and fact records")
            title = one_line(args.title, "title")
            prefix = PREFIXES[args.kind]
            record_id = safe_record_id(prefix, f"{scope}|{title}|{args.text}", args.record_id)
            if any(f"record:{record_id}" in snap.content for snap in snaps.values()):
                raise RuntimeError(f"Record ID already exists: {record_id}")
            if behavior_like(args.text):
                warnings.append("Record text resembles a behavioral rule; verify that AGENTS.md is not the correct location")

            if args.kind == "decision":
                block = decision_block(record_id, title, args.text, args, timestamp)
            elif args.kind == "fact":
                block = fact_block(record_id, title, args.text, args, timestamp)
            else:
                block = todo_block(record_id, title, args.text, args, timestamp)
            changes[args.kind] = append_block(changes[args.kind], block)
            event = f"- {timestamp} — added {record_id}: {title}"

        elif args.kind == "resolve":
            if not args.todo_id:
                raise ValueError("--todo-id is required for resolve")
            todo_id = args.todo_id
            if not re.fullmatch(r"T-[A-Za-z0-9._-]+", todo_id):
                raise ValueError("--todo-id must match T-[A-Za-z0-9._-]+")
            matched_block: str | None = None
            new_todo = changes["todo"]
            for match in RECORD_BLOCK_RE.finditer(changes["todo"]):
                if match.group("id") == todo_id:
                    matched_block = match.group(0)
                    new_todo = changes["todo"][: match.start()] + changes["todo"][match.end() :]
                    break
            if matched_block is None:
                raise RuntimeError(f"Todo record not found: {todo_id}")
            changes["todo"] = re.sub(r"\n{3,}", "\n\n", new_todo).rstrip() + "\n"
            event = f"- {timestamp} — resolved {todo_id}: {record_title(matched_block, todo_id)}"
            record_id = todo_id

        else:  # summary
            if args.text is None or not args.text.strip():
                raise ValueError("--text is required for summary")
            changes["summary"] = update_summary_text(changes["summary"], args.text)
            event = f"- {timestamp} — updated working summary"

        decisions = count_records(changes["decision"], "D-")
        todos = count_records(changes["todo"], "T-")
        facts = count_records(changes["fact"], "F-")
        summary = changes["summary"]
        summary = replace_managed_section(
            summary,
            MANAGED_INDEX_START,
            MANAGED_INDEX_END,
            build_index(decisions, todos, facts, timestamp),
        )
        events = record_events_from_summary(summary)
        events.append(event)
        summary = replace_managed_section(
            summary,
            MANAGED_RECENT_START,
            MANAGED_RECENT_END,
            build_recent(events),
        )
        changes["summary"] = summary

        changed_paths = [str(paths[key]) for key, content in changes.items() if content != snaps[key].content]
        result: dict[str, Any] = {
            "schema_version": 1,
            "scope_root": str(scope),
            "kind": args.kind,
            "record_id": record_id,
            "changed_paths": changed_paths,
            "counts_after": {"decisions": decisions, "open_todos": todos, "facts": facts},
            "warnings": warnings,
            "dry_run": not args.execute,
            "written": False,
            "read_back_verified": False,
        }

        if args.execute:
            if args.confirm_scope != str(scope):
                raise RuntimeError("--confirm-scope must exactly match the absolute scope root")
            file_changes = {paths[key]: content for key, content in changes.items() if content != snaps[key].content}
            expected = {path: snaps[key] for key, path in paths.items() if path in file_changes}
            atomic_replace_many(file_changes, expected)
            for path, expected_content in file_changes.items():
                actual = path.read_text(encoding="utf-8")
                if actual != expected_content:
                    raise RuntimeError(f"Read-back verification failed: {path}")
            result["dry_run"] = False
            result["written"] = True
            result["read_back_verified"] = True

        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
