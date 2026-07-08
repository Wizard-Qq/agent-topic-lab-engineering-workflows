from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "tools" / "setup_local_plugin.py"


class PackageTests(unittest.TestCase):
    def test_validator_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "validate_package.py"), "--root", str(ROOT)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        self.assertTrue(result["ok"])

    def test_skill_line_budgets(self) -> None:
        for skill in (
            "code-contribution",
            "git-commit-conventions",
            "workspace-governance",
            "harness-loop-engineering",
            "reproducible-project-scaffolding",
        ):
            lines = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
            self.assertLess(len(lines), 500)

    def test_build_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            first = Path(temp) / "first.zip"
            second = Path(temp) / "second.zip"
            for output in (first, second):
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "tools" / "build_package.py"),
                        "--root",
                        str(ROOT),
                        "--output",
                        str(output),
                    ],
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), hashlib.sha256(second.read_bytes()).hexdigest())


    def test_release_please_updates_all_version_sources(self) -> None:
        config = json.loads((ROOT / "release-please-config.json").read_text(encoding="utf-8"))
        extra = config["packages"]["."]["extra-files"]
        paths = {item["path"] for item in extra}
        expected = {
            "VERSION",
            ".codex-plugin/plugin.json",
            "skills/workspace-governance/SKILL.md",
            "skills/harness-loop-engineering/SKILL.md",
            "skills/reproducible-project-scaffolding/SKILL.md",
            "skills/code-contribution/SKILL.md",
            "skills/git-commit-conventions/SKILL.md",
        }
        self.assertTrue(expected <= paths)
        for path in expected - {".codex-plugin/plugin.json"}:
            self.assertIn("x-release-please-version", (ROOT / path).read_text(encoding="utf-8"))

    def test_built_archive_has_one_versioned_root_and_no_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "package.zip"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "build_package.py"), "--root", str(ROOT), "--output", str(output)],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
            roots = {name.split("/", 1)[0] for name in names}
            self.assertEqual(roots, {"agent-topic-lab-engineering-workflows-3.1.1"})
            self.assertFalse(any("__pycache__" in name or name.endswith((".pyc", ".pyo")) for name in names))

    def test_build_rejects_external_symbolic_link(self) -> None:
        if not hasattr(Path, "symlink_to"):
            self.skipTest("symbolic links are unavailable")
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "package"
            shutil.copytree(
                ROOT,
                source,
                ignore=shutil.ignore_patterns("dist", "__pycache__", "*.pyc", "*.pyo"),
            )
            external = base / "outside-secret.txt"
            external.write_text("must-not-be-packaged", encoding="utf-8")
            link = source / "external-link.txt"
            try:
                link.symlink_to(external)
            except OSError as exc:
                self.skipTest(f"cannot create symbolic link: {exc}")
            output = base / "package.zip"
            proc = subprocess.run(
                [sys.executable, str(source / "tools" / "build_package.py"), "--root", str(source), "--output", str(output)],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("symbolic links are not allowed", json.loads(proc.stdout)["error"])
            self.assertFalse(output.exists())

    def test_validator_rejects_symbolic_link_with_structured_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "package"
            shutil.copytree(
                ROOT,
                source,
                ignore=shutil.ignore_patterns("dist", "__pycache__", "*.pyc", "*.pyo"),
            )
            external = base / "outside.txt"
            external.write_text("outside", encoding="utf-8")
            try:
                (source / "external-link.txt").symlink_to(external)
            except OSError as exc:
                self.skipTest(f"cannot create symbolic link: {exc}")
            proc = subprocess.run(
                [sys.executable, str(source / "tools" / "validate_package.py"), "--root", str(source)],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertEqual(proc.stderr, "")
            data = json.loads(proc.stdout)
            self.assertFalse(data["ok"])
            self.assertIn("symbolic links are not allowed", data["errors"][0])


    def test_build_rejects_sensitive_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "package"
            shutil.copytree(
                ROOT,
                source,
                ignore=shutil.ignore_patterns("dist", "__pycache__", "*.pyc", "*.pyo"),
            )
            (source / ".env").write_text("TOKEN=must-not-ship\n", encoding="utf-8")
            output = base / "package.zip"
            proc = subprocess.run(
                [sys.executable, str(source / "tools" / "build_package.py"), "--root", str(source), "--output", str(output)],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertFalse(data["ok"])
            self.assertIn("sensitive local file", data["error"])
            self.assertFalse(output.exists())

    def test_build_excludes_common_local_environment_directories(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "package"
            shutil.copytree(
                ROOT,
                source,
                ignore=shutil.ignore_patterns("dist", "__pycache__", "*.pyc", "*.pyo"),
            )
            (source / ".venv" / "lib").mkdir(parents=True)
            (source / ".venv" / "lib" / "local-secret.txt").write_text("not shipped", encoding="utf-8")
            (source / ".ruff_cache").mkdir()
            (source / ".ruff_cache" / "cache.bin").write_bytes(b"cache")
            output = base / "package.zip"
            proc = subprocess.run(
                [sys.executable, str(source / "tools" / "build_package.py"), "--root", str(source), "--output", str(output)],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
            self.assertFalse(any("/.venv/" in name or "/.ruff_cache/" in name for name in names))

    def test_marketplace_staging_rejects_sensitive_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "package"
            shutil.copytree(
                ROOT,
                source,
                ignore=shutil.ignore_patterns("dist", "__pycache__", "*.pyc", "*.pyo"),
            )
            (source / "service-account.json").write_text("{}\n", encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(source / "tools" / "setup_local_plugin.py"),
                    "--source",
                    str(source),
                    "--scope",
                    "repo",
                    "--root",
                    str(base / "target"),
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("sensitive local file", json.loads(proc.stdout)["error"])

    def test_matrix_timeout_terminates_nested_process_tree(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tests = root / "tests"
            tests.mkdir()
            (tests / "__init__.py").write_text("", encoding="utf-8")
            (tests / "test_hang.py").write_text(
                "import subprocess, sys, time, unittest\n"
                "class Hang(unittest.TestCase):\n"
                "    def test_hang(self):\n"
                "        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "        time.sleep(60)\n",
                encoding="utf-8",
            )
            started = time.monotonic()
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "run_test_matrix.py"),
                    "--root",
                    str(root),
                    "--module",
                    "tests.test_hang",
                    "--timeout-seconds",
                    "1",
                    "--no-progress",
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            self.assertLess(time.monotonic() - started, 10)
            data = json.loads(proc.stdout)
            self.assertTrue(data["results"][0]["timed_out"])

    def test_marketplace_staging_execute(self) -> None:
        with tempfile.TemporaryDirectory(prefix="plugin install ") as temp:
            repo_root = Path(temp) / "repo"
            repo_root.mkdir()
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SETUP),
                    "--source",
                    str(ROOT),
                    "--scope",
                    "repo",
                    "--root",
                    str(repo_root),
                    "--execute",
                    "--confirm-plugin-name",
                    "agent-topic-lab-engineering-workflows",
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["source_copied"])
            self.assertTrue(data["marketplace_updated"])
            staged = repo_root / "plugins" / "agent-topic-lab-engineering-workflows"
            market = repo_root / ".agents" / "plugins" / "marketplace.json"
            self.assertTrue((staged / ".codex-plugin" / "plugin.json").is_file())
            market_data = json.loads(market.read_text(encoding="utf-8"))
            self.assertEqual(market_data["plugins"][0]["source"]["path"], "./plugins/agent-topic-lab-engineering-workflows")

    def test_marketplace_staging_rejects_recursive_destination(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(SETUP),
                "--source",
                str(ROOT),
                "--scope",
                "repo",
                "--root",
                str(ROOT),
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("inside the source tree", json.loads(proc.stdout)["error"])

    def test_marketplace_staging_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="plugin path ") as temp:
            base = Path(temp)
            repo_plan = subprocess.run(
                [
                    sys.executable,
                    str(SETUP),
                    "--source",
                    str(ROOT),
                    "--scope",
                    "repo",
                    "--root",
                    str(base / "repo root"),
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(repo_plan.returncode, 0, repo_plan.stdout + repo_plan.stderr)
            repo_data = json.loads(repo_plan.stdout)
            self.assertEqual(
                repo_data["marketplace_entry"]["source"]["path"],
                "./plugins/agent-topic-lab-engineering-workflows",
            )
            self.assertFalse(repo_data["source_copied"])

            personal_plan = subprocess.run(
                [
                    sys.executable,
                    str(SETUP),
                    "--source",
                    str(ROOT),
                    "--scope",
                    "personal",
                    "--root",
                    str(base / "home root"),
                ],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            self.assertEqual(personal_plan.returncode, 0, personal_plan.stdout + personal_plan.stderr)
            personal_data = json.loads(personal_plan.stdout)
            self.assertEqual(
                personal_data["marketplace_entry"]["source"]["path"],
                "./.codex/plugins/agent-topic-lab-engineering-workflows",
            )



    def test_publish_workflow_rejects_untrusted_workflow_run_and_serializes_release(self) -> None:
        publish = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.workflow_run.event == 'push'", publish)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", publish)
        self.assertIn("group: publish-main", publish)
        self.assertIn("cancel-in-progress: false", publish)
        release_pr = (ROOT / ".github" / "workflows" / "release-pr.yml").read_text(encoding="utf-8")
        self.assertIn("group: release-pr-main", release_pr)

    def test_release_is_created_only_after_validation_and_asset_build(self) -> None:
        release_pr = (ROOT / ".github" / "workflows" / "release-pr.yml").read_text(encoding="utf-8")
        publish = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
        self.assertIn("skip-github-release: true", release_pr)
        self.assertIn("--require-official-validator", publish)
        self.assertIn("--run-tests", publish)
        self.assertLess(publish.index("build_package.py"), publish.index("gh release create"))
        self.assertLess(publish.index("sha256sum"), publish.index("gh release create"))
        self.assertNotIn("gh release upload", publish)


    def test_skill_eval_runner_executes_adapter_contract(self) -> None:
        tool = ROOT / "tools" / "run_skill_evals.py"
        inventory = subprocess.run(
            [sys.executable, str(tool), "--root", str(ROOT)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        self.assertEqual(inventory.returncode, 0, inventory.stdout + inventory.stderr)
        inventory_data = json.loads(inventory.stdout)
        self.assertFalse(inventory_data["executed"])
        self.assertGreaterEqual(inventory_data["case_count"], 40)
        with tempfile.TemporaryDirectory() as temp:
            adapter = Path(temp) / "adapter.py"
            adapter.write_text(
                "import json,sys\n"
                "d=json.load(open(sys.argv[1],encoding='utf-8'))\n"
                "print(json.dumps({'triggered': bool(d.get('should_trigger')), 'selected_skills':[d['skill']] if d.get('should_trigger') else [], 'assertion_results':[True]*len(d.get('assertions',[])), 'client':'fixture', 'model':'fixture'}))\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(tool), "--root", str(ROOT), "--limit", "3", "--adapter-json", json.dumps([sys.executable, str(adapter)])],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["passed"])
            self.assertEqual(data["passed_count"], data["case_count"])


if __name__ == "__main__":
    unittest.main()
