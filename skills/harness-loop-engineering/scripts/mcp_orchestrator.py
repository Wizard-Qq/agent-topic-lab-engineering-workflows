#!/usr/bin/env python3
"""Select a bounded trusted MCP set and render project-local Codex configuration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

from harness_common import RISK_ORDER, load_toml, project_root
from mcp_policy import catalog_digest, select_servers, validate_catalog
from runtime_security import run_process


def substitute_argv(values: list[str], root: Path) -> list[str]:
    return [value.replace("{python}", sys.executable).replace("{project}", str(root)) for value in values]


def render_server(server: dict[str, Any], root: Path) -> list[str]:
    lines = ["", f"[mcp_servers.{server['id']}]", "enabled = true"]
    transport = server.get("transport", "stdio")
    if transport == "stdio":
        argv = substitute_argv(server["argv"], root)
        lines.append("command = " + json.dumps(argv[0]))
        if len(argv) > 1:
            lines.append("args = [" + ", ".join(json.dumps(value) for value in argv[1:]) + "]")
    else:
        lines.append("url = " + json.dumps(server["url"]))
    enabled_tools = server.get("enabled_tools", [])
    disabled_tools = server.get("disabled_tools", [])
    if enabled_tools:
        lines.append("enabled_tools = [" + ", ".join(json.dumps(value) for value in enabled_tools) + "]")
    if disabled_tools:
        lines.append("disabled_tools = [" + ", ".join(json.dumps(value) for value in disabled_tools) + "]")
    lines.append("default_tools_approval_mode = " + json.dumps(server.get("default_tools_approval_mode", "prompt")))
    lines.append("startup_timeout_sec = " + str(int(server.get("startup_timeout_sec", 10))))
    lines.append("tool_timeout_sec = " + str(int(server.get("tool_timeout_sec", 60))))
    if server.get("required") is not None:
        lines.append("required = " + ("true" if server.get("required") else "false"))
    return lines


def render(selected: list[dict[str, Any]], root: Path, catalog_hash: str) -> str:
    lines = [
        "# Generated project-local MCP configuration.",
        f"# Catalog SHA-256: {catalog_hash}",
        "# External-write and destructive tools remain approval-gated.",
    ]
    for server in selected:
        lines.extend(render_server(server, root))
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--profile", default="default")
    parser.add_argument("--require", action="append", default=[])
    parser.add_argument("--max-risk", choices=list(RISK_ORDER), default="read-only")
    parser.add_argument("--output", default=".codex/config.toml")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--allow-sensitive-server", action="append", default=[])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args()
    try:
        root = project_root(Path(args.project))
        catalog_path = root / ".harness" / "mcp.catalog.toml"
        catalog = load_toml(catalog_path)
        profiles = load_toml(root / ".harness" / "mcp.profiles.toml").get("profiles", {})
        profile = profiles.get(args.profile)
        if not isinstance(profile, dict):
            raise ValueError("Unknown MCP profile")
        servers = catalog.get("servers", [])
        catalog_errors = validate_catalog(servers, root)
        profile_risk = profile.get("max_risk", args.max_risk)
        if profile_risk not in RISK_ORDER:
            raise ValueError("Unknown profile max_risk")
        max_risk = min(args.max_risk, profile_risk, key=lambda value: RISK_ORDER[value])
        required = set(profile.get("required_capabilities", [])) | set(args.require)
        selected, missing = (
            select_servers(
                servers,
                required,
                max_risk,
                profile.get("preferred_servers", []),
                max_selected=int(profile.get("max_selected_servers", 8)),
            )
            if not catalog_errors
            else ([], sorted(required))
        )
        missing_environment = {
            server["id"]: [name for name in server.get("required_env", []) if not os.environ.get(name)]
            for server in selected
        }
        missing_environment = {key: value for key, value in missing_environment.items() if value}
        sensitive = [
            server["id"]
            for server in selected
            if RISK_ORDER[server.get("risk", "read-only")] >= RISK_ORDER["external-write"]
        ]
        unauthorized_sensitive = sorted(set(sensitive) - set(args.allow_sensitive_server))
        profile_requires_self_test = bool(profile.get("require_self_test", False))
        run_self_tests = bool(args.self_test)
        if args.self_test and args.confirm_project != str(root):
            raise ValueError("MCP self-tests execute project commands and require exact --confirm-project")
        if args.execute and profile_requires_self_test and not args.self_test:
            raise ValueError("This profile requires a confirmed --self-test before configuration can be written")
        self_tests = {}
        if run_self_tests and not catalog_errors and not missing:
            for server in selected:
                test_argv = server.get("self_test_argv")
                if not test_argv:
                    self_tests[server["id"]] = {"passed": False, "error": "self_test_argv is not configured"}
                    continue
                result = run_process(
                    substitute_argv(test_argv, root),
                    root,
                    float(server.get("startup_timeout_sec", 10)),
                    max_capture_bytes=262144,
                ).to_dict()
                self_tests[server["id"]] = {
                    "passed": result["returncode"] == 0 and not result["timed_out"],
                    "result": result,
                }
        self_tests_ready = (
            not profile_requires_self_test
            or (run_self_tests and bool(self_tests) and all(item.get("passed") for item in self_tests.values()))
        )
        text = render(selected, root, catalog_digest(catalog_path)) if not missing and not catalog_errors else ""
        output_path = (root / args.output).resolve()
        if output_path != root and root.resolve() not in output_path.parents:
            raise ValueError("Output must remain inside the project")
        ready = not catalog_errors and not missing and not missing_environment and not unauthorized_sensitive and self_tests_ready
        wrote = False
        if args.execute:
            if args.confirm_project != str(root):
                raise ValueError("Exact project confirmation required")
            if not ready:
                raise ValueError("MCP plan is not ready for unattended project-local rendering")
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(text, encoding="utf-8", newline="\n")
            wrote = True
        result = {
            "schema_version": 2,
            "project_root": str(root),
            "profile": args.profile,
            "required_capabilities": sorted(required),
            "max_risk": max_risk,
            "selected_servers": selected,
            "missing_capabilities": missing,
            "catalog_errors": catalog_errors,
            "sensitive_servers": sensitive,
            "unauthorized_sensitive_servers": unauthorized_sensitive,
            "self_test_required": profile_requires_self_test,
            "self_test_executed": run_self_tests,
            "self_test_pending": profile_requires_self_test and not run_self_tests,
            "self_tests": self_tests,
            "missing_environment": missing_environment,
            "rendered_config": text,
            "output": str(output_path),
            "wrote": wrote,
            "ready": ready,
            "network_performed": None if run_self_tests else False,
            "network_note": (
                "Self-test commands executed; network use depends on the approved server command."
                if run_self_tests
                else "No server command was executed."
            ),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if ready else 3
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "ready": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
