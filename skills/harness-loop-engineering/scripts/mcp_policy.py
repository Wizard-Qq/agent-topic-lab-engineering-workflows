"""Deterministic MCP catalog validation and bounded server selection."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from harness_common import RISK_ORDER
from runtime_security import normalize_relative_path, sha256_file

ALLOWED_TRANSPORTS = {"stdio", "http", "sse", "streamable-http"}
ALLOWED_APPROVAL_MODES = {"auto", "prompt", "approve"}


def validate_catalog(servers: list[dict[str, Any]], root: Path, *, max_servers: int = 64) -> list[str]:
    errors: list[str] = []
    if len(servers) > max_servers:
        errors.append(f"catalog contains {len(servers)} servers; maximum is {max_servers}")
    ids = [server.get("id") for server in servers]
    if any(not isinstance(value, str) or not value for value in ids):
        errors.append("every MCP server requires a non-empty id")
    if len(ids) != len(set(ids)):
        errors.append("duplicate MCP server id")
    for server in servers:
        server_id = str(server.get("id", "<unknown>"))
        risk = server.get("risk", "read-only")
        if risk not in RISK_ORDER:
            errors.append(f"{server_id}: unknown risk {risk}")
        transport = server.get("transport", "stdio")
        if transport not in ALLOWED_TRANSPORTS:
            errors.append(f"{server_id}: unsupported transport {transport}")
        capabilities = server.get("capabilities", [])
        if not isinstance(capabilities, list) or not capabilities or not all(isinstance(x, str) and x for x in capabilities):
            errors.append(f"{server_id}: capabilities must be a non-empty string array")
        enabled_tools = server.get("enabled_tools", [])
        if not isinstance(enabled_tools, list) or not all(isinstance(x, str) and x for x in enabled_tools):
            errors.append(f"{server_id}: enabled_tools must be a string array")
        approval = server.get("default_tools_approval_mode", "prompt")
        if approval not in ALLOWED_APPROVAL_MODES:
            errors.append(f"{server_id}: invalid default_tools_approval_mode")
        if not server.get("trust_source"):
            errors.append(f"{server_id}: missing trust_source")
        if transport == "stdio":
            argv = server.get("argv")
            if not isinstance(argv, list) or not argv or not all(isinstance(x, str) and x for x in argv):
                errors.append(f"{server_id}: stdio servers require argv as a string array")
            self_test = server.get("self_test_argv")
            if self_test is not None and (not isinstance(self_test, list) or not self_test or not all(isinstance(x, str) and x for x in self_test)):
                errors.append(f"{server_id}: self_test_argv must be a non-empty string array")
            source_path = server.get("source_path")
            source_sha256 = server.get("source_sha256")
            if server.get("trust_source") == "project-local":
                if not source_path or not source_sha256:
                    errors.append(f"{server_id}: project-local server requires source_path and source_sha256")
                else:
                    try:
                        relative = normalize_relative_path(str(source_path))
                        source = (root / relative).resolve()
                        if root.resolve() not in source.parents:
                            raise ValueError("source escapes project")
                        if not source.is_file():
                            errors.append(f"{server_id}: source_path does not exist")
                        elif sha256_file(source) != str(source_sha256):
                            errors.append(f"{server_id}: source_sha256 mismatch")
                    except Exception as exc:
                        errors.append(f"{server_id}: invalid source evidence: {exc}")
        else:
            url = str(server.get("url", ""))
            if not url.startswith("https://"):
                errors.append(f"{server_id}: remote MCP URL must use HTTPS")
            if server.get("risk") in {"external-write", "destructive"} and not server.get("oauth_required", False):
                errors.append(f"{server_id}: external-write remote server must require OAuth")
    return errors


def select_servers(
    servers: list[dict[str, Any]],
    required: set[str],
    max_risk: str,
    preferred: list[str],
    *,
    max_selected: int = 8,
) -> tuple[list[dict[str, Any]], list[str]]:
    candidates = [
        server
        for server in servers
        if server.get("enabled", False)
        and server.get("risk", "read-only") in RISK_ORDER
        and RISK_ORDER[server.get("risk", "read-only")] <= RISK_ORDER[max_risk]
    ]
    candidates.sort(
        key=lambda server: (
            preferred.index(server["id"]) if server["id"] in preferred else len(preferred) + 1,
            RISK_ORDER[server.get("risk", "read-only")],
            server["id"],
        )
    )
    available = set().union(*(set(server.get("capabilities", [])) for server in candidates)) if candidates else set()
    missing = sorted(required - available)
    if missing:
        return [], missing

    uncovered = set(required)
    selected: list[dict[str, Any]] = []
    while uncovered:
        if len(selected) >= max_selected:
            return [], sorted(uncovered)
        ranked: list[tuple[int, int, int, str, dict[str, Any]]] = []
        for server in candidates:
            if server in selected:
                continue
            gain = len(uncovered & set(server.get("capabilities", [])))
            if gain:
                preference = preferred.index(server["id"]) if server["id"] in preferred else len(preferred) + 1
                ranked.append((-gain, RISK_ORDER[server.get("risk", "read-only")], preference, server["id"], server))
        if not ranked:
            return [], sorted(uncovered)
        ranked.sort(key=lambda item: item[:4])
        chosen = ranked[0][4]
        selected.append(chosen)
        uncovered -= set(chosen.get("capabilities", []))
    return selected, []


def catalog_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
