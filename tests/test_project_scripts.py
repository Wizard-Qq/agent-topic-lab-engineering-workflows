from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
INSPECT = ROOT / "skills" / "code-contribution" / "scripts" / "inspect_project.py"
PLAN = ROOT / "skills" / "code-contribution" / "scripts" / "plan_validation.py"


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        cwd=str(cwd) if cwd else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def git(repo: Path, *args: str) -> None:
    proc = run("git", "-C", str(repo), *args)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)


class ProjectScriptTests(unittest.TestCase):
    def make_project(self, root: Path, conflicting_lock: bool = False) -> None:
        git(root, "init", "-b", "main")
        git(root, "config", "user.name", "Test User")
        git(root, "config", "user.email", "test@example.invalid")

        backend_source = root.parent / f"{root.name}-backend-source"
        backend_source.mkdir()
        git(backend_source, "init", "-b", "main")
        git(backend_source, "config", "user.name", "Test User")
        git(backend_source, "config", "user.email", "test@example.invalid")
        (backend_source / "backend.txt").write_text("backend\n", encoding="utf-8")
        git(backend_source, "add", "backend.txt")
        git(backend_source, "commit", "-m", "feat: initialize backend")

        (root / "frontend").mkdir()
        (root / ".github" / "workflows").mkdir(parents=True)
        package = {
            "name": "frontend",
            "packageManager": "pnpm@9.0.0",
            "scripts": {
                "test": "vitest",
                "lint": "eslint .",
                "typecheck": "tsc --noEmit",
                "build": "vite build",
            },
        }
        (root / "frontend" / "package.json").write_text(json.dumps(package), encoding="utf-8")
        (root / "frontend" / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
        if conflicting_lock:
            (root / "frontend" / "package-lock.json").write_text("{}\n", encoding="utf-8")
        (root / ".github" / "workflows" / "ci.yaml").write_text("name: ci\n", encoding="utf-8")
        (root / "AGENTS.md").write_text("root rules\n", encoding="utf-8")
        (root / "frontend" / "AGENTS.override.md").write_text("frontend override\n", encoding="utf-8")
        (root / "README.md").write_text("test\n", encoding="utf-8")
        git(root, "add", ".")
        git(root, "commit", "-m", "chore: initialize parent")

        proc = run(
            "git",
            "-c",
            "protocol.file.allow=always",
            "-C",
            str(root),
            "submodule",
            "add",
            str(backend_source),
            "backend",
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr)
        git(root, "commit", "-am", "chore: add backend submodule")

    def test_project_inspection_and_instruction_chain(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            self.make_project(root)
            proc = run(
                sys.executable,
                str(INSPECT),
                "--repo",
                str(root),
                "--cwd",
                str(root / "frontend"),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["project_identity"]["verified"])
            self.assertEqual(data["frontend"]["package_manager"]["selected"], "pnpm")
            paths = [item["relative_path"] for item in data["instructions"]["project_chain"]]
            self.assertEqual(paths, ["AGENTS.md", "frontend/AGENTS.override.md"])
            self.assertIn(".github/workflows/ci.yaml", data["ci"]["workflow_files"])

    def test_uninitialized_backend_submodule_is_still_verified(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project with spaces"
            root.mkdir()
            self.make_project(root)
            proc = run("git", "-C", str(root), "submodule", "deinit", "-f", "backend")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            proc = run(sys.executable, str(INSPECT), "--repo", str(root), "--cwd", str(root))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["project_identity"]["verified"])
            self.assertTrue(data["project_identity"]["required_markers"]["backend_gitlink_in_index"])

    def test_package_manager_conflict_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            self.make_project(root, conflicting_lock=True)
            proc = run(sys.executable, str(INSPECT), "--repo", str(root), "--cwd", str(root))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["frontend"]["package_manager"]["status"], "conflict")

    def test_validation_plan(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            self.make_project(root)
            proc = run(
                sys.executable,
                str(PLAN),
                "--repo",
                str(root),
                "--path",
                "frontend/src/api/client.ts",
                "--path",
                "README.md",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertIn("frontend", data["categories"])
            self.assertIn("documentation", data["categories"])
            argv = [item["argv"] for item in data["commands"]]
            self.assertIn(["pnpm", "typecheck"], argv)
            self.assertIn(["pnpm", "build"], argv)


if __name__ == "__main__":
    unittest.main()
