from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from tests.test_reproducible_scaffolding import create_project, run

ROOT = Path(__file__).resolve().parents[1]


def write_valid_locks(project: Path, suffix: str = "a") -> None:
    (project / "env" / "conda-lock.yml").write_text(
        "metadata:\n  platforms: [linux-64]\npackage:\n  - name: python\n    version: '3.12'\n",
        encoding="utf-8",
    )
    (project / "python" / "uv.lock").write_text(
        f'version = 1\nrevision = 3\n[[package]]\nname = "fixture"\nversion = "0.1.{0 if suffix == "a" else 1}"\n',
        encoding="utf-8",
    )
    (project / "R" / "renv.lock").write_text(
        json.dumps({"R": {"Version": "4.4.0"}, "Packages": {"renv": {"Version": "1.0.0"}}}),
        encoding="utf-8",
    )
    (project / "containers" / "base-image.lock.json").write_text(
        json.dumps({"schema_version": 1, "image": "example.invalid/base", "digest": "sha256:" + suffix * 64}),
        encoding="utf-8",
    )


def git_commit_all(project: Path, message: str) -> str:
    run("git", "add", ".", cwd=project)
    proc = run("git", "commit", "-m", message, cwd=project)
    if proc.returncode != 0:
        raise RuntimeError(proc.stdout + proc.stderr)
    return run("git", "rev-parse", "HEAD", cwd=project).stdout.strip()


class ReleaseInvariantTests(unittest.TestCase):
    def test_strict_run_binding_rejects_new_commit_and_new_locks(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            run("git", "init", "-b", "main", cwd=project)
            run("git", "config", "user.name", "Test User", cwd=project)
            run("git", "config", "user.email", "test@example.invalid", cwd=project)
            write_valid_locks(project, "a")
            input_path = project / "data" / "input.txt"
            input_path.write_text("input-a\n", encoding="utf-8")
            old_commit = git_commit_all(project, "chore: add locked fixture")
            output_path = project / "results" / "output.txt"
            proc = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "run",
                "--input", str(input_path),
                "--output", str(output_path),
                "--",
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(output_path)!r}).write_text('result-a\\n')",
                cwd=project,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            run_id = json.loads(proc.stdout)["run_id"]

            before = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "gate", "--strict", "--run-id", run_id,
                cwd=project,
            )
            before_data = json.loads(before.stdout)
            run_check = next(item for item in before_data["checks"] if item["name"] == "successful_traceable_run")
            self.assertTrue(run_check["passed"], before.stdout)

            write_valid_locks(project, "b")
            (project / "README.md").write_text((project / "README.md").read_text(encoding="utf-8") + "\nchanged source\n", encoding="utf-8")
            new_commit = git_commit_all(project, "feat: change source and locks")
            self.assertNotEqual(old_commit, new_commit)

            after = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "gate", "--strict", "--run-id", run_id,
                cwd=project,
            )
            self.assertEqual(after.returncode, 3, after.stdout + after.stderr)
            after_data = json.loads(after.stdout)
            run_check = next(item for item in after_data["checks"] if item["name"] == "successful_traceable_run")
            self.assertFalse(run_check["passed"])
            errors = "\n".join(run_check["detail"]["errors"])
            self.assertIn("current HEAD", errors)
            self.assertIn("current lock hashes", errors)

    def test_package_validator_rejects_incomplete_integrity_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "package.zip"
            build = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "build_package.py"), "--root", str(ROOT), "--output", str(output)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            extract = Path(temp) / "extract"
            with zipfile.ZipFile(output) as archive:
                archive.extractall(extract)
            package_root = next(extract.iterdir())
            target = package_root / "docs" / "RESEARCH-SOURCES.md"
            target.write_text(target.read_text(encoding="utf-8") + "\ntampered\n", encoding="utf-8")
            checksum = package_root / "SHA256SUMS"
            checksum.write_text(
                "\n".join(line for line in checksum.read_text(encoding="utf-8").splitlines() if "docs/RESEARCH-SOURCES.md" not in line) + "\n",
                encoding="utf-8",
            )
            (package_root / "MANIFEST.json").write_text('{"not":"valid"}\n', encoding="utf-8")
            validate = subprocess.run(
                [sys.executable, str(package_root / "tools" / "validate_package.py"), "--root", str(package_root)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            self.assertNotEqual(validate.returncode, 0)
            data = json.loads(validate.stdout)
            self.assertFalse(data["ok"])
            joined = "\n".join(data["errors"])
            self.assertIn("manifest_schema_version", joined)
            self.assertIn("checksums_exact_file_set", joined)

    def test_build_does_not_mutate_source_release_metadata(self) -> None:
        before = {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ("MANIFEST.json", "SHA256SUMS")
            if (ROOT / name).is_file()
        }
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "package.zip"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "build_package.py"), "--root", str(ROOT), "--output", str(output)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        after = {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in before
        }
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
