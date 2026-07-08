#!/usr/bin/env python3
"""Validate roles, write isolation, MCP capability coverage, and loop budgets."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from harness_common import RISK_ORDER, load_toml, project_root
from mcp_policy import select_servers, validate_catalog
from runtime_security import normalize_relative_path, paths_overlap


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--task-type", default="implementation")
    parser.add_argument("--required-capability", action="append", default=[])
    parser.add_argument("--max-risk", choices=list(RISK_ORDER), default="read-only")
    args = parser.parse_args()
    try:
        root = project_root(Path(args.project))
        project = load_toml(root / ".harness" / "project.toml")
        loop = load_toml(root / ".harness" / "loop.toml")
        role_data = load_toml(root / ".harness" / "roles.toml")
        profile_data = load_toml(root / ".harness" / "mcp.profiles.toml")
        catalog_path = root / ".harness" / "mcp.catalog.toml"
        catalog = load_toml(catalog_path)

        roles = role_data.get("roles", [])
        role_ids = [role.get("id") for role in roles]
        duplicate_roles = sorted({item for item in role_ids if role_ids.count(item) > 1})
        task_types = role_data.get("task_types", {})
        task_known = args.task_type in task_types
        requested_roles = task_types.get(args.task_type, []) if task_known else []
        selected = [role for role in roles if role.get("id") in requested_roles]
        selected_ids = {role.get("id") for role in selected}
        missing_roles = sorted(set(requested_roles) - selected_ids)

        path_errors: list[str] = []
        normalized_writes: dict[str, list[str]] = {}
        for role in selected:
            normalized: list[str] = []
            for value in role.get("write_paths", []):
                try:
                    normalized.append(normalize_relative_path(str(value)))
                except Exception as exc:
                    path_errors.append(f"{role.get('id')}: {exc}")
            normalized_writes[str(role.get("id"))] = normalized

        conflicts: list[dict[str, object]] = []
        for index, left in enumerate(selected):
            for right in selected[index + 1 :]:
                overlaps: list[list[str]] = []
                for left_path in normalized_writes.get(str(left.get("id")), []):
                    for right_path in normalized_writes.get(str(right.get("id")), []):
                        if paths_overlap(left_path, right_path):
                            overlaps.append([left_path, right_path])
                if overlaps:
                    conflicts.append({"left": left.get("id"), "right": right.get("id"), "paths": overlaps})

        profile_name = project.get("harness", {}).get("mcp_profile", "default")
        profile = profile_data.get("profiles", {}).get(profile_name)
        profile_known = isinstance(profile, dict)
        profile = profile if profile_known else {}
        profile_risk = profile.get("max_risk", args.max_risk)
        risk_valid = profile_risk in RISK_ORDER
        max_risk = min(args.max_risk, profile_risk, key=lambda value: RISK_ORDER[value]) if risk_valid else args.max_risk
        required = set(args.required_capability) | set(profile.get("required_capabilities", []))
        catalog_errors = validate_catalog(catalog.get("servers", []), root)
        selected_servers, missing_capabilities = (
            select_servers(
                catalog.get("servers", []),
                required,
                max_risk,
                profile.get("preferred_servers", []),
                max_selected=int(profile.get("max_selected_servers", 8)),
            )
            if not catalog_errors and risk_valid
            else ([], sorted(required))
        )

        inner = loop.get("inner_loop", {})
        budgets = {
            key: inner.get(key)
            for key in ("max_iterations", "max_seconds", "command_timeout_seconds", "repeated_failure_limit")
        }
        verification_commands = inner.get("verify", [])
        budget_ready = all(isinstance(value, int) and value > 0 for value in budgets.values())
        verification_ready = (
            isinstance(verification_commands, list)
            and bool(verification_commands)
            and all(isinstance(command, list) and command and all(isinstance(item, str) for item in command) for command in verification_commands)
        )
        readiness = {
            "task_ready": task_known and bool(requested_roles),
            "role_ready": not duplicate_roles and not missing_roles and bool(selected),
            "write_isolation_ready": not path_errors and not conflicts,
            "profile_ready": profile_known and risk_valid,
            "capability_ready": not catalog_errors and not missing_capabilities,
            "verification_ready": verification_ready,
            "budget_ready": budget_ready,
        }
        ready = all(readiness.values())
        output = {
            "schema_version": 2,
            "project_root": str(root),
            "task_type": args.task_type,
            "task_known": task_known,
            "selected_roles": selected,
            "duplicate_role_ids": duplicate_roles,
            "missing_roles": missing_roles,
            "path_errors": path_errors,
            "write_conflicts": conflicts,
            "mcp_profile": profile_name,
            "required_capabilities": sorted(required),
            "max_risk": max_risk,
            "selected_mcp_servers": [server.get("id") for server in selected_servers],
            "missing_capabilities": missing_capabilities,
            "mcp_catalog_errors": catalog_errors,
            "verification_commands": verification_commands,
            "budgets": budgets,
            "readiness": readiness,
            "ready": ready,
            "writes_performed": False,
            "network_performed": False,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0 if ready else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "ready": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
