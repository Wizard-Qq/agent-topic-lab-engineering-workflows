from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "harness-loop-engineering" / "scripts"


def run_script(name: str, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *args],
        cwd=str(cwd) if cwd else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_project(root: Path, transport: str = "stdio") -> None:
    write(
        root / ".harness" / "project.toml",
        '''[project]
name = "fixture"
slug = "fixture"
version = "0.1.0"
[harness]
mcp_profile = "default"
''',
    )
    write(
        root / ".harness" / "loop.toml",
        f'''[inner_loop]
max_iterations = 2
max_seconds = 30
command_timeout_seconds = 5
repeated_failure_limit = 2
verify = [[{json.dumps(sys.executable)}, "-c", "raise SystemExit(1)"]]
[outer_loop]
minimum_episode_count = 2
minimum_failure_occurrences = 2
require_pull_request = true
''',
    )
    write(
        root / ".harness" / "roles.toml",
        '''[[roles]]
id = "planner"
write_paths = []
[[roles]]
id = "implementer"
write_paths = ["src"]
[task_types]
implementation = ["planner", "implementer"]
''',
    )
    server = (
        '''[[servers]]
id = "local"
enabled = true
transport = "stdio"
argv = ["{python}", "-c", "print(1)"]
enabled_tools = ["inspect"]
default_tools_approval_mode = "prompt"
startup_timeout_sec = 10
tool_timeout_sec = 60
required = false
capabilities = ["project.inspect", "provenance.read"]
risk = "read-only"
trust_source = "fixture"
required_env = []
'''
        if transport == "stdio"
        else f'''[[servers]]
id = "local"
enabled = true
transport = {json.dumps(transport)}
url = "http://localhost.invalid/mcp"
capabilities = ["project.inspect"]
risk = "read-only"
trust_source = "fixture"
required_env = []
'''
    )
    write(root / ".harness" / "mcp.catalog.toml", server)
    write(
        root / ".harness" / "mcp.profiles.toml",
        '''[profiles.default]
required_capabilities = ["project.inspect"]
max_risk = "read-only"
preferred_servers = ["local"]
''',
    )


class HarnessLoopTests(unittest.TestCase):
    def test_plan_is_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            proc = run_script("plan_harness.py", "--project", str(root))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ready"])
            self.assertEqual([role["id"] for role in data["selected_roles"]], ["planner", "implementer"])

    def test_mcp_minimum_selection_and_project_local_output(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            proc = run_script("mcp_orchestrator.py", "--project", str(root))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual([server["id"] for server in data["selected_servers"]], ["local"])
            self.assertTrue(data["ready"])
            self.assertFalse(data["wrote"])
            self.assertIn("[mcp_servers.local]", data["rendered_config"])


    def test_mcp_preserves_project_path_with_spaces_as_one_argument(self) -> None:
        with tempfile.TemporaryDirectory(prefix="harness path ") as temp:
            root = Path(temp) / "project with spaces"
            root.mkdir()
            make_project(root)
            catalog = root / ".harness" / "mcp.catalog.toml"
            catalog.write_text(
                catalog.read_text(encoding="utf-8").replace(
                    'argv = ["{python}", "-c", "print(1)"]',
                    'argv = ["{python}", "tools/project_mcp_server.py", "--project", "{project}"]',
                ),
                encoding="utf-8",
            )
            proc = run_script("mcp_orchestrator.py", "--project", str(root))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            parsed = tomllib.loads(data["rendered_config"])
            self.assertEqual(
                parsed["mcp_servers"]["local"]["args"],
                ["tools/project_mcp_server.py", "--project", str(root.resolve())],
            )


    def test_mcp_required_self_test_does_not_execute_during_unconfirmed_plan(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            profile = root / ".harness" / "mcp.profiles.toml"
            profile.write_text(
                profile.read_text(encoding="utf-8") + "require_self_test = true\n",
                encoding="utf-8",
            )
            catalog = root / ".harness" / "mcp.catalog.toml"
            marker = root / "self-test-ran.txt"
            catalog.write_text(
                catalog.read_text(encoding="utf-8").replace(
                    'trust_source = "fixture"',
                    'trust_source = "fixture"\nself_test_argv = ["{python}", "-c", "from pathlib import Path; Path(\'self-test-ran.txt\').write_text(\'ran\')"]',
                ),
                encoding="utf-8",
            )
            plan = run_script("mcp_orchestrator.py", "--project", str(root))
            self.assertEqual(plan.returncode, 3, plan.stdout + plan.stderr)
            data = json.loads(plan.stdout)
            self.assertTrue(data["self_test_pending"])
            self.assertFalse(data["self_test_executed"])
            self.assertFalse(marker.exists())

            denied = run_script("mcp_orchestrator.py", "--project", str(root), "--self-test")
            self.assertEqual(denied.returncode, 2, denied.stdout + denied.stderr)
            self.assertFalse(marker.exists())

            confirmed = run_script(
                "mcp_orchestrator.py",
                "--project",
                str(root),
                "--self-test",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(confirmed.returncode, 0, confirmed.stdout + confirmed.stderr)
            self.assertTrue(marker.exists())

    def test_mcp_execute_does_not_implicitly_run_optional_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            marker = root / "self-test-ran.txt"
            catalog = root / ".harness" / "mcp.catalog.toml"
            catalog.write_text(
                catalog.read_text(encoding="utf-8").replace(
                    'trust_source = "fixture"',
                    'trust_source = "fixture"\nself_test_argv = ["{python}", "-c", "from pathlib import Path; Path(\'self-test-ran.txt\').write_text(\'ran\')"]',
                ),
                encoding="utf-8",
            )
            proc = run_script(
                "mcp_orchestrator.py",
                "--project",
                str(root),
                "--execute",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["wrote"])
            self.assertFalse(data["self_test_executed"])
            self.assertFalse(marker.exists())

    def test_process_capture_is_memory_bounded_and_reports_full_size(self) -> None:
        sys.path.insert(0, str(SCRIPTS))
        try:
            from runtime_security import run_process
            with tempfile.TemporaryDirectory() as temp:
                result = run_process(
                    [sys.executable, "-c", "import sys; sys.stdout.write('x' * 5000000)"],
                    Path(temp),
                    30,
                    max_capture_bytes=1024,
                )
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout_bytes, 5_000_000)
            self.assertTrue(result.stdout_truncated)
            self.assertLessEqual(len("\n".join(result.stdout_tail).encode("utf-8")), 1024)
        finally:
            if str(SCRIPTS) in sys.path:
                sys.path.remove(str(SCRIPTS))

    def test_mcp_execute_writes_only_project_local_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            proc = run_script(
                "mcp_orchestrator.py",
                "--project",
                str(root),
                "--execute",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["wrote"])
            target = root / ".codex" / "config.toml"
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_text(encoding="utf-8"), data["rendered_config"])

    def test_project_mcp_server_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            proc = run_script("project_mcp_server.py", "--project", str(root), "--self-test")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["inspection"]["project"]["slug"], "fixture")

    def test_adapter_write_boundary_violation_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-m", "chore: initialize fixture"], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            adapter = json.dumps(
                [
                    sys.executable,
                    "-c",
                    "from pathlib import Path; Path('forbidden.txt').write_text('bad')",
                ]
            )
            proc = run_script(
                "loop_runner.py",
                "--project",
                str(root),
                "--adapter-json",
                adapter,
                "--allow-write-path",
                "src",
                "--execute",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "write_boundary_violation")


    def test_mcp_reports_missing_required_environment_without_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            catalog = root / ".harness" / "mcp.catalog.toml"
            catalog.write_text(
                catalog.read_text(encoding="utf-8").replace("required_env = []", "required_env = [\"FIXTURE_SECRET_TOKEN\"]"),
                encoding="utf-8",
            )
            proc = run_script("mcp_orchestrator.py", "--project", str(root))
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertFalse(data["ready"])
            self.assertEqual(data["missing_environment"], {"local": ["FIXTURE_SECRET_TOKEN"]})
            self.assertNotIn("secret-value", proc.stdout)

    def test_mcp_rejects_unsupported_or_insecure_transport(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root, transport="http")
            proc = run_script("mcp_orchestrator.py", "--project", str(root))
            self.assertNotEqual(proc.returncode, 0)
            data = json.loads(proc.stdout)
            self.assertTrue(any("HTTPS" in item for item in data.get("catalog_errors", [])))

    def test_loop_dry_run_uses_budgets(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            proc = run_script("loop_runner.py", "--project", str(root))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["dry_run"])
            self.assertEqual(data["budgets"]["max_iterations"], 2)

    def test_loop_stops_without_unbounded_repair(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            proc = run_script(
                "loop_runner.py",
                "--project",
                str(root),
                "--execute",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "repair_required")
            self.assertEqual(len(data["iterations"]), 1)
            self.assertTrue((root / ".harness" / "episodes" / data["episode_id"] / "episode.json").is_file())

    def test_repair_adapter_runs_in_filesystem_sandbox_without_git(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            adapter = json.dumps([sys.executable, "-c", "import sys"])
            proc = run_script(
                "loop_runner.py",
                "--project",
                str(root),
                "--adapter-json",
                adapter,
                "--allow-write-path",
                "src",
                "--execute",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertIn(json.loads(proc.stdout)["status"], {"repeated_failure", "adapter_failed"})

    def test_promotion_gate_never_auto_promotes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / "baseline.json"
            candidate = root / "candidate.json"
            baseline.write_text(json.dumps({"evaluation_set": "v1", "evaluation_set_sha256": "a" * 64, "command_sha256": "b" * 64, "trials": 10, "metrics": {"pass_rate": 0.7}, "samples": [{"passed": i < 7} for i in range(10)], "required_checks": {"completed": True}}), encoding="utf-8")
            candidate.write_text(
                json.dumps(
                    {
                        "evaluation_set": "v1",
                        "evaluation_set_sha256": "a" * 64,
                        "command_sha256": "c" * 64,
                        "trials": 10,
                        "metrics": {"pass_rate": 0.9},
                        "samples": [{"passed": i < 9} for i in range(10)],
                        "required_checks": {"safety": True, "regression": True},
                    }
                ),
                encoding="utf-8",
            )
            proc = run_script(
                "promotion_gate.py",
                "--baseline",
                str(baseline),
                "--candidate",
                str(candidate),
                "--primary",
                "pass_rate",
                "--min-improvement",
                "0.1",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["passed"])
            self.assertFalse(data["auto_promote"])
            self.assertEqual(data["decision"], "eligible_for_review")


if __name__ == "__main__":
    unittest.main()
