from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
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


def make_project(root: Path) -> None:
    write(root / ".harness" / "project.toml", '''[project]
name = "fixture"
slug = "fixture"
version = "0.1.0"
[harness]
mcp_profile = "default"
''')
    write(root / ".harness" / "loop.toml", f'''[inner_loop]
max_iterations = 2
max_seconds = 30
command_timeout_seconds = 5
repeated_failure_limit = 2
max_capture_bytes = 100000
sandbox_max_bytes = 10000000
verify = [[{json.dumps(sys.executable)}, "-c", "raise SystemExit(1)"]]
''')
    write(root / ".harness" / "roles.toml", '''[[roles]]
id = "planner"
write_paths = []
[[roles]]
id = "implementer"
write_paths = ["src"]
[task_types]
implementation = ["planner", "implementer"]
''')
    write(root / ".harness" / "mcp.catalog.toml", '''[[servers]]
id = "local"
enabled = true
transport = "stdio"
argv = ["{python}", "-c", "print(1)"]
capabilities = ["project.inspect"]
risk = "read-only"
trust_source = "fixture"
required_env = []
enabled_tools = ["inspect"]
default_tools_approval_mode = "prompt"
startup_timeout_sec = 10
tool_timeout_sec = 60
required = false
''')
    write(root / ".harness" / "mcp.profiles.toml", '''[profiles.default]
required_capabilities = ["project.inspect"]
max_risk = "read-only"
preferred_servers = ["local"]
max_selected_servers = 4
''')


def git_init(root: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-m", "chore: initialize"], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class AuditRegressionTests(unittest.TestCase):
    def test_planner_rejects_invalid_readiness_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            unknown = run_script("plan_harness.py", "--project", str(root), "--task-type", "missing")
            self.assertEqual(unknown.returncode, 3, unknown.stdout + unknown.stderr)
            self.assertFalse(json.loads(unknown.stdout)["ready"])

            capability = run_script(
                "plan_harness.py",
                "--project", str(root),
                "--required-capability", "network.impossible",
            )
            self.assertEqual(capability.returncode, 3, capability.stdout + capability.stderr)
            self.assertFalse(json.loads(capability.stdout)["readiness"]["capability_ready"])

            write(root / ".harness" / "roles.toml", '''[[roles]]
id = "planner"
write_paths = ["src"]
[[roles]]
id = "implementer"
write_paths = ["src/sub/file.py"]
[task_types]
implementation = ["planner", "implementer"]
''')
            overlap = run_script("plan_harness.py", "--project", str(root))
            self.assertEqual(overlap.returncode, 3, overlap.stdout + overlap.stderr)
            data = json.loads(overlap.stdout)
            self.assertFalse(data["readiness"]["write_isolation_ready"])
            self.assertTrue(data["write_conflicts"])

    def test_loop_blocks_preexisting_dirty_out_of_scope_change(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            (root / "src").mkdir()
            (root / "out.txt").write_text("baseline\n", encoding="utf-8")
            git_init(root)
            (root / "out.txt").write_text("dirty\n", encoding="utf-8")
            write(root / ".harness" / "loop.toml", f'''[inner_loop]
max_iterations = 2
max_seconds = 30
command_timeout_seconds = 5
repeated_failure_limit = 2
max_capture_bytes = 100000
sandbox_max_bytes = 10000000
verify = [[{json.dumps(sys.executable)}, "-c", "from pathlib import Path; raise SystemExit(0 if Path('src/fixed.txt').exists() else 1)"]]
''')
            adapter = json.dumps([
                sys.executable, "-c",
                "from pathlib import Path; Path('out.txt').write_text('changed\\n'); Path('src/fixed.txt').write_text('ok\\n')",
            ])
            proc = run_script(
                "loop_runner.py", "--project", str(root),
                "--adapter-json", adapter,
                "--allow-write-path", "src",
                "--execute", "--confirm-project", str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "write_boundary_violation")
            self.assertEqual((root / "out.txt").read_text(encoding="utf-8"), "dirty\n")
            self.assertFalse((root / "src" / "fixed.txt").exists())

    def test_loop_redacts_secret_in_episode(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            token = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
            code = f"import sys; sys.stderr.write({token!r}+'\\n'); raise SystemExit(1)"
            write(root / ".harness" / "loop.toml", f'''[inner_loop]
max_iterations = 1
max_seconds = 30
command_timeout_seconds = 5
repeated_failure_limit = 2
max_capture_bytes = 100000
sandbox_max_bytes = 10000000
verify = [[{json.dumps(sys.executable)}, "-c", {json.dumps(code)}]]
''')
            proc = run_script(
                "loop_runner.py", "--project", str(root),
                "--execute", "--confirm-project", str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            episode = root / ".harness" / "episodes" / data["episode_id"]
            text = "\n".join(path.read_text(encoding="utf-8") for path in episode.glob("*") if path.is_file())
            self.assertNotIn(token, text)
            self.assertIn("<REDACTED>", text)

    def test_candidate_runner_rejects_out_of_scope_change_without_mutating_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            (root / "src").mkdir()
            (root / "src" / "value.txt").write_text("bad\n", encoding="utf-8")
            (root / "outside.txt").write_text("safe\n", encoding="utf-8")
            git_init(root)
            adapter = json.dumps([
                sys.executable, "-c",
                "from pathlib import Path; Path('src/value.txt').write_text('good\\n'); Path('outside.txt').write_text('bad\\n')",
            ])
            evaluation = json.dumps([
                sys.executable, "-c",
                "from pathlib import Path; raise SystemExit(0 if Path('src/value.txt').read_text().strip() == 'good' else 1)",
            ])
            proc = run_script(
                "candidate_runner.py", "--project", str(root),
                "--adapter-json", adapter,
                "--evaluation-json", evaluation,
                "--allow-write", "src",
                "--execute", "--confirm-project", str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("out-of-scope", json.loads(proc.stdout)["error"])
            self.assertEqual((root / "outside.txt").read_text(encoding="utf-8"), "safe\n")
            self.assertEqual((root / "src" / "value.txt").read_text(encoding="utf-8"), "bad\n")


    def test_candidate_evaluation_side_effects_are_not_committed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            (root / "src").mkdir()
            git_init(root)
            adapter = json.dumps([
                sys.executable,
                "-c",
                "from pathlib import Path; Path('src').mkdir(exist_ok=True); Path('src/fix.txt').write_text('fixed')",
            ])
            evaluation = json.dumps([
                sys.executable,
                "-c",
                "from pathlib import Path; import sys; Path('evaluation-side-effect.txt').write_text('temporary'); sys.exit(0 if Path('src/fix.txt').exists() else 1)",
            ])
            proc = run_script(
                "candidate_runner.py",
                "--project",
                str(root),
                "--adapter-json",
                adapter,
                "--evaluation-json",
                evaluation,
                "--allow-write",
                "src",
                "--execute",
                "--commit",
                "--confirm-project",
                str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["committed"])
            self.assertFalse((root / "evaluation-side-effect.txt").exists())
            tree = subprocess.run(
                ["git", "-C", str(root), "ls-tree", "-r", "--name-only", data["branch"]],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(tree.returncode, 0, tree.stdout + tree.stderr)
            self.assertNotIn("evaluation-side-effect.txt", tree.stdout.splitlines())
            self.assertIn("src/fix.txt", tree.stdout.splitlines())

    def test_candidate_runner_creates_reviewable_branch_after_passing_evaluation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_project(root)
            (root / "src").mkdir()
            (root / "src" / "value.txt").write_text("bad\n", encoding="utf-8")
            git_init(root)
            adapter = json.dumps([
                sys.executable, "-c",
                "from pathlib import Path; Path('src/value.txt').write_text('good\\n')",
            ])
            evaluation = json.dumps([
                sys.executable, "-c",
                "from pathlib import Path; raise SystemExit(0 if Path('src/value.txt').read_text().strip() == 'good' else 1)",
            ])
            proc = run_script(
                "candidate_runner.py", "--project", str(root),
                "--adapter-json", adapter,
                "--evaluation-json", evaluation,
                "--allow-write", "src",
                "--execute", "--commit",
                "--confirm-project", str(root.resolve()),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["committed"])
            self.assertFalse(data["auto_push"])
            self.assertFalse(data["auto_pr"])
            branch_oid = subprocess.run(
                ["git", "-C", str(root), "rev-parse", data["branch"]],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            self.assertEqual(branch_oid.returncode, 0, branch_oid.stderr)
            self.assertEqual(branch_oid.stdout.strip(), data["commit_oid"])
            self.assertEqual((root / "src" / "value.txt").read_text(encoding="utf-8"), "bad\n")
            proposal = Path(data["proposal_dir"]) / "proposal.json"
            self.assertTrue(proposal.is_file())


if __name__ == "__main__":
    unittest.main()
