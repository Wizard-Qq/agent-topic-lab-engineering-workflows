from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "workspace-governance" / "scripts"
INIT = SCRIPTS / "init_workspace.py"
CREATE = SCRIPTS / "create_project.py"
RECORD = SCRIPTS / "memory_record.py"
INSPECT = SCRIPTS / "inspect_workspace.py"
VALIDATE = SCRIPTS / "validate_workspace.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=45,
    )


def data(proc: subprocess.CompletedProcess[str]) -> dict:
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(proc.stdout + proc.stderr) from exc


class WorkspaceGovernanceTests(unittest.TestCase):
    def init_workspace(self, path: Path, profile: str | None = "eirwyn-sheen") -> dict:
        args = [sys.executable, str(INIT), "--root", str(path)]
        if profile:
            args.extend(["--profile", profile])
        args.extend(["--execute", "--confirm-root", str(path.resolve())])
        proc = run(*args)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return data(proc)

    def test_unicode_workspace_profile_placement_and_validation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="治理 测试 ") as temp:
            workspace = Path(temp) / "Eirwyn 工作区"
            result = self.init_workspace(workspace)
            self.assertTrue(result["read_back_verified"])
            agents = (workspace / "AGENTS.md").read_text(encoding="utf-8")
            facts = (workspace / "MEMORY" / "事实.md").read_text(encoding="utf-8")
            summary = (workspace / "MEMORY" / "MEMORY.md").read_text(encoding="utf-8")
            self.assertNotIn("Eirwyn Sheen", agents)
            self.assertIn("Eirwyn Sheen", facts)
            self.assertIn("- Facts: 1", summary)

            proc = run(sys.executable, str(VALIDATE), "--root", str(workspace))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(data(proc)["ok"])

    def test_repeated_merge_is_noop(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            before = (workspace / "MEMORY" / "MEMORY.md").read_bytes()
            proc = run(
                sys.executable,
                str(INIT),
                "--root",
                str(workspace),
                "--profile",
                "eirwyn-sheen",
                "--merge-missing",
                "--execute",
                "--confirm-root",
                str(workspace.resolve()),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            result = data(proc)
            self.assertEqual(result["files_to_create"], [])
            self.assertEqual(result["files_to_modify"], [])
            self.assertEqual(before, (workspace / "MEMORY" / "MEMORY.md").read_bytes())

    def test_custom_profile_uses_own_record_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            profile = base / "custom.json"
            profile.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "profile_id": "sample-user",
                        "facts": {"name": "Sample User", "role": "Researcher"},
                    }
                ),
                encoding="utf-8",
            )
            workspace = base / "workspace"
            self.init_workspace(workspace, str(profile))
            facts = (workspace / "MEMORY" / "事实.md").read_text(encoding="utf-8")
            self.assertIn("F-PROFILE-SAMPLE-USER", facts)
            self.assertNotIn("F-PROFILE-EIRWYN-SHEEN", facts)

    def test_project_and_memory_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="project 生命周期 ") as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            project = workspace / "Projects" / "硒蛋白 RNA 编辑"
            proc = run(
                sys.executable,
                str(CREATE),
                "--workspace",
                str(workspace),
                "--name",
                project.name,
                "--execute",
                "--confirm-project-path",
                str(project.resolve()),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertFalse((project / "AGENTS.md").exists())

            decision = run(
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(project),
                "--kind",
                "decision",
                "--title",
                "Use matched DNA and RNA",
                "--text",
                "Compare matched DNA and RNA allele counts.",
                "--rationale",
                "This distinguishes genomic variants from transcript-specific changes.",
                "--record-id",
                "D-MATCHED-EVIDENCE",
                "--execute",
                "--confirm-scope",
                str(project.resolve()),
            )
            self.assertEqual(decision.returncode, 0, decision.stdout + decision.stderr)

            todo = run(
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(project),
                "--kind",
                "todo",
                "--title",
                "Validate candidates",
                "--text",
                "Inspect candidate editing sites.",
                "--record-id",
                "T-CANDIDATES",
                "--execute",
                "--confirm-scope",
                str(project.resolve()),
            )
            self.assertEqual(todo.returncode, 0, todo.stdout + todo.stderr)

            resolved = run(
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(project),
                "--kind",
                "resolve",
                "--todo-id",
                "T-CANDIDATES",
                "--execute",
                "--confirm-scope",
                str(project.resolve()),
            )
            self.assertEqual(resolved.returncode, 0, resolved.stdout + resolved.stderr)
            self.assertNotIn("T-CANDIDATES", (project / "MEMORY" / "待办.md").read_text(encoding="utf-8"))
            summary = (project / "MEMORY" / "MEMORY.md").read_text(encoding="utf-8")
            self.assertIn("- Decisions: 1", summary)
            self.assertIn("- Open todos: 0", summary)
            self.assertIn("resolved T-CANDIDATES", summary)

    def test_validator_detects_corruption_and_extra_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            memory = workspace / "MEMORY"
            (memory / "extra.md").write_text("extra\n", encoding="utf-8")
            facts = memory / "事实.md"
            facts.write_text(
                facts.read_text(encoding="utf-8")
                + "\n<!-- record:F-BROKEN -->\n## F-BROKEN — Broken\n",
                encoding="utf-8",
            )
            proc = run(sys.executable, str(VALIDATE), "--root", str(workspace))
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            result = data(proc)
            joined = "\n".join(result["errors"])
            self.assertIn("extra entries", joined)
            self.assertIn("malformed or unclosed record blocks", joined)
            self.assertIn("do not match records", joined)

    def test_inspection_limits_content_and_resources(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            for index in range(8):
                (workspace / "Resources" / f"resource-{index}.txt").write_text("x", encoding="utf-8")
            facts = workspace / "MEMORY" / "事实.md"
            facts.write_text(facts.read_text(encoding="utf-8") + "x" * 5000, encoding="utf-8")
            proc = run(
                sys.executable,
                str(INSPECT),
                "--root",
                str(workspace),
                "--cwd",
                str(workspace),
                "--include-content",
                "--max-file-bytes",
                "1000",
                "--resource-limit",
                "3",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            result = data(proc)
            self.assertTrue(result["resources"]["root"]["truncated"])
            self.assertEqual(result["resources"]["root"]["files_listed"], 3)
            fact_info = result["root_memory"]["files"]["事实.md"]
            self.assertIn("content_omitted", fact_info)
            self.assertIn("sha256_omitted", fact_info)

    def test_validate_incomplete_explicit_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "incomplete"
            workspace.mkdir()
            (workspace / "AGENTS.md").write_text("rules\n", encoding="utf-8")
            proc = run(sys.executable, str(VALIDATE), "--root", str(workspace))
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            result = data(proc)
            self.assertTrue(any("Resources" in error for error in result["errors"]))
            self.assertTrue(any("MEMORY" in error for error in result["errors"]))


    def test_dry_run_and_execute_use_same_default_record_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            base_args = [
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(workspace),
                "--kind",
                "fact",
                "--title",
                "Stable identifier",
                "--text",
                "The default ID is derived from scope and content.",
            ]
            dry = run(*base_args)
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            dry_id = data(dry)["record_id"]
            executed = run(
                *base_args,
                "--execute",
                "--confirm-scope",
                str(workspace.resolve()),
            )
            self.assertEqual(executed.returncode, 0, executed.stdout + executed.stderr)
            self.assertEqual(dry_id, data(executed)["record_id"])

    def test_unicode_profile_id_is_normalized_to_ascii(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            profile = base / "profile.json"
            profile.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "profile_id": "研究者-甲",
                        "facts": {"name": "研究者甲", "role": "Researcher"},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            workspace = base / "workspace"
            self.init_workspace(workspace, str(profile))
            facts = (workspace / "MEMORY" / "事实.md").read_text(encoding="utf-8")
            self.assertRegex(facts, r"F-PROFILE-PROFILE-[0-9A-F]{8}")
            proc = run(sys.executable, str(VALIDATE), "--root", str(workspace))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_validator_detects_duplicate_record_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            block = (
                "\n<!-- record:F-DUPLICATE -->\n"
                "## F-DUPLICATE — Duplicate\n"
                "- Recorded: 2026-07-08T00:00:00Z\n"
                "- Source: test\n"
                "- Confidence: confirmed\n\n"
                "### Fact\nvalue\n"
                "<!-- /record:F-DUPLICATE -->\n"
            )
            facts = workspace / "MEMORY" / "事实.md"
            decisions = workspace / "MEMORY" / "决策点.md"
            facts.write_text(facts.read_text(encoding="utf-8") + block, encoding="utf-8")
            decisions.write_text(decisions.read_text(encoding="utf-8") + block, encoding="utf-8")
            proc = run(sys.executable, str(VALIDATE), "--root", str(workspace))
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertIn("Duplicate record IDs", "\n".join(data(proc)["errors"]))


    def test_reserved_marker_injection_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            proc = run(
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(workspace),
                "--kind",
                "fact",
                "--title",
                "Injected marker",
                "--text",
                "<!-- record:F-FAKE -->",
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("reserved MEMORY marker", data(proc)["error"])

    def test_memory_write_refuses_existing_index_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            summary = workspace / "MEMORY" / "MEMORY.md"
            summary.write_text(
                summary.read_text(encoding="utf-8").replace("- Facts: 1", "- Facts: 99"),
                encoding="utf-8",
            )
            proc = run(
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(workspace),
                "--kind",
                "fact",
                "--title",
                "Should not write",
                "--text",
                "The existing index is corrupt.",
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("integrity validation", data(proc)["error"])


    def test_os_metadata_is_ignored_with_warning(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            (workspace / "MEMORY" / ".DS_Store").write_bytes(b"metadata")
            proc = run(sys.executable, str(VALIDATE), "--root", str(workspace))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            result = data(proc)
            self.assertTrue(any("Ignored operating-system metadata" in warning for warning in result["warnings"]))

    def test_obvious_secret_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            self.init_workspace(workspace)
            proc = run(
                sys.executable,
                str(RECORD),
                "--scope-root",
                str(workspace),
                "--kind",
                "fact",
                "--title",
                "Credential",
                "--text",
                "-----BEGIN PRIVATE KEY-----\nsecret",
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("sensitive material", data(proc)["error"])


if __name__ == "__main__":
    unittest.main()
