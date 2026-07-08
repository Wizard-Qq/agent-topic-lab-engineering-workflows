from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "reproducible-project-scaffolding" / "scripts"
SCAFFOLD = SCRIPTS / "scaffold_project.py"


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        cwd=str(cwd) if cwd else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def create_project(base: Path, profile: str = "generic", workflow: str = "none") -> Path:
    destination = base / "project with space"
    proc = run(
        sys.executable,
        str(SCAFFOLD),
        "--name",
        "Fixture Project",
        "--slug",
        "fixture-project",
        "--description",
        "Traceable fixture",
        "--profile",
        profile,
        "--workflow",
        workflow,
        "--destination",
        str(destination),
        "--execute",
        "--confirm-destination",
        str(destination.resolve()),
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stdout + proc.stderr)
    return destination


class ReproducibleScaffoldingTests(unittest.TestCase):
    def test_dry_run_does_not_create_or_fake_locks(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "new-project"
            proc = run(
                sys.executable,
                str(SCAFFOLD),
                "--name",
                "Example",
                "--slug",
                "example",
                "--description",
                "Example project",
                "--destination",
                str(destination),
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["dry_run"])
            self.assertFalse(destination.exists())
            self.assertEqual(data["locks_created"], [])

    def test_bioinformatics_project_contains_expected_layers(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp), profile="bioinformatics", workflow="snakemake")
            env = (project / "env" / "environment.yml").read_text(encoding="utf-8")
            self.assertIn("bioconda", env)
            self.assertIn("samtools", env)
            self.assertTrue((project / "workflow" / "Snakefile").is_file())
            self.assertTrue((project / "tools" / "harnessctl.py").is_file())
            self.assertFalse((project / "env" / "conda-lock.yml").exists())
            self.assertFalse((project / "python" / "uv.lock").exists())

    def test_r_bootstrap_is_guarded(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            profile = (project / "R" / ".Rprofile").read_text(encoding="utf-8")
            bootstrap = (project / "R" / "bootstrap.R").read_text(encoding="utf-8")
            self.assertIn("file.exists", profile)
            self.assertIn("requireNamespace", bootstrap)
            self.assertIn("renv::init", bootstrap)

    def test_release_workflow_is_reviewed_versioned_and_non_clobbering(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            workflow = (project / ".github" / "workflows" / "release-pr.yml").read_text(encoding="utf-8") + "\n" + (project / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
            self.assertIn("release-please-action@5c625bfb5d1ff62eadeeb3772007f7f66fdcf071", workflow)
            self.assertIn("gate --strict", workflow)
            self.assertIn("git archive", workflow)
            self.assertIn("gzip -n", workflow)
            self.assertIn("sha256sum", workflow)
            self.assertNotIn("--clobber", workflow)
            self.assertIn("github.event.workflow_run.event == 'push'", workflow)
            self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", workflow)
            self.assertIn("group: publish-main", workflow)
            self.assertIn("group: release-pr-main", workflow)
            for workflow_path in (project / ".github" / "workflows").glob("*.y*ml"):
                source = workflow_path.read_text(encoding="utf-8")
                for target in re.findall(r"^\s*-\s+uses:\s+([^\s#]+)", source, re.MULTILINE):
                    if not target.startswith("./"):
                        self.assertRegex(target, r"@[0-9a-f]{40}$")

    def test_generated_harnessctl_help_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            proc = run(sys.executable, str(project / "tools" / "harnessctl.py"), "--help", cwd=project)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("usage: harnessctl.py", proc.stdout)
            self.assertIn("command-specific options", proc.stdout)

    def test_generated_harnessctl_resolves_project_from_script_location(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            project = create_project(base)
            outside = base / "outside cwd"
            outside.mkdir()
            plan = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "plan",
                "--task-type",
                "analysis",
                cwd=outside,
            )
            self.assertEqual(plan.returncode, 0, plan.stdout + plan.stderr)
            self.assertTrue(json.loads(plan.stdout)["ready"])
            gate = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "gate",
                cwd=outside,
            )
            self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
            self.assertTrue(json.loads(gate.stdout)["passed"])

    def test_generated_release_uses_locked_environment_for_verification(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            workflow = (project / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
            self.assertIn("runs-on: [self-hosted, linux, reproducible]", workflow)
            self.assertIn('micromamba run -p "$GITHUB_WORKSPACE/.envs/main" uv run', workflow)
            self.assertNotIn("-- uv run --project python pytest", workflow)

    def test_release_evidence_rejects_external_artifact_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            project = create_project(base)
            external = base / "external.tar.gz"
            external.write_bytes(b"external")
            gate = project / "provenance" / "reports" / "gate.json"
            gate.parent.mkdir(parents=True, exist_ok=True)
            gate.write_text("{}", encoding="utf-8")
            proc = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "release-evidence",
                "--run-id",
                "missing",
                "--gate-report",
                str(gate),
                "--artifact",
                str(external),
                "--output",
                str(project / "provenance" / "reports" / "evidence.json"),
                cwd=project,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("--artifact must remain inside the project", json.loads(proc.stdout)["error"])

    def test_non_strict_gate_reports_missing_locks_as_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            proc = run(sys.executable, str(project / "tools" / "harnessctl.py"), "gate", cwd=project)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["passed"])
            names = {item["name"] for item in data["warnings"]}
            self.assertIn("lock:env/conda-lock.yml", names)
            self.assertIn("successful_traceable_run", names)

    def test_provenance_run_records_ro_crate_and_lock_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            git_init = run("git", "init", "-b", "main", cwd=project)
            self.assertEqual(git_init.returncode, 0, git_init.stderr)
            run("git", "config", "user.name", "Test User", cwd=project)
            run("git", "config", "user.email", "test@example.invalid", cwd=project)
            run("git", "add", ".", cwd=project)
            commit = run("git", "commit", "-m", "chore: initialize fixture", cwd=project)
            self.assertEqual(commit.returncode, 0, commit.stdout + commit.stderr)
            output = project / "results" / "example.txt"
            command = [
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "run",
                "--output",
                str(output),
                "--",
                sys.executable,
                "-c",
                f"from pathlib import Path; Path({str(output)!r}).write_text('ok')",
            ]
            proc = run(*command, cwd=project)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            run_dir = project / "provenance" / "runs" / data["run_id"]
            self.assertTrue((run_dir / "run.json").is_file())
            self.assertTrue((run_dir / "ro-crate-metadata.json").is_file())
            self.assertEqual(data["status"], "passed")
            self.assertTrue(data["git"]["commit"])
            self.assertEqual(len(data["environment_locks"]), 4)
            self.assertEqual(data["outputs"][0]["sha256"], "2689367b205c16ce32ed4200942b8b8b1e262dfc70d9bc9fbc77c49699a4f1df")


    def test_oci_attestation_verifier_follows_descriptor_graph(self) -> None:
        def write_blob(layout: Path, document: dict) -> dict:
            raw = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
            digest = hashlib.sha256(raw).hexdigest()
            target = layout / "blobs" / "sha256" / digest
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            return {
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "digest": f"sha256:{digest}",
                "size": len(raw),
            }

        def build_archive(base: Path, include_attestations: bool) -> Path:
            layout = base / "layout"
            layout.mkdir()
            (layout / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}', encoding="utf-8")
            config = write_blob(layout, {})
            image_manifest = {
                "schemaVersion": 2,
                "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": config,
                "layers": [],
            }
            image_descriptor = write_blob(layout, image_manifest)
            image_descriptor["platform"] = {"os": "linux", "architecture": "amd64"}
            manifests = [image_descriptor]
            if include_attestations:
                provenance = write_blob(layout, {
                    "_type": "https://in-toto.io/Statement/v1",
                    "subject": [],
                    "predicateType": "https://slsa.dev/provenance/v1",
                    "predicate": {},
                })
                sbom = write_blob(layout, {
                    "_type": "https://in-toto.io/Statement/v1",
                    "subject": [],
                    "predicateType": "https://spdx.dev/Document",
                    "predicate": {},
                })
                attestation_manifest = {
                    "schemaVersion": 2,
                    "mediaType": "application/vnd.oci.image.manifest.v1+json",
                    "artifactType": "application/vnd.docker.attestation.manifest.v1+json",
                    "config": config,
                    "layers": [provenance, sbom],
                }
                attestation_descriptor = write_blob(layout, attestation_manifest)
                attestation_descriptor.update({
                    "platform": {"os": "unknown", "architecture": "unknown"},
                    "annotations": {
                        "vnd.docker.reference.type": "attestation-manifest",
                        "vnd.docker.reference.digest": image_descriptor["digest"],
                    },
                })
                manifests.append(attestation_descriptor)
            else:
                write_blob(layout, {
                    "predicateType": "https://slsa.dev/provenance/v1",
                    "artifactType": "application/spdx+json",
                })
            (layout / "index.json").write_text(
                json.dumps({"schemaVersion": 2, "manifests": manifests}),
                encoding="utf-8",
            )
            archive_path = base / "image.oci.tar"
            with tarfile.open(archive_path, "w") as archive:
                for child in sorted(layout.rglob("*")):
                    archive.add(child, arcname=child.relative_to(layout).as_posix(), recursive=False)
            return archive_path

        spec = importlib.util.spec_from_file_location("provenance_common_test", SCRIPTS / "provenance_common.py")
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            valid_dir = base / "valid"
            invalid_dir = base / "invalid"
            valid_dir.mkdir()
            invalid_dir.mkdir()
            valid = module.inspect_oci_attestations(build_archive(valid_dir, True))
            invalid = module.inspect_oci_attestations(build_archive(invalid_dir, False))
            self.assertTrue(valid["archive_valid"], valid)
            self.assertTrue(valid["provenance_verified"], valid)
            self.assertTrue(valid["sbom_verified"], valid)
            self.assertFalse(invalid["provenance_verified"], invalid)
            self.assertFalse(invalid["sbom_verified"], invalid)

    def test_environment_plan_uses_bioinformatics_platforms_and_container_digest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp), profile="bioinformatics")
            inspect = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "env",
                "lock",
                cwd=project,
            )
            self.assertEqual(inspect.returncode, 0, inspect.stdout + inspect.stderr)
            data = json.loads(inspect.stdout)
            self.assertNotIn("win-64", data["platforms"])
            lock = project / "containers" / "base-image.lock.json"
            lock.write_text(
                json.dumps({"schema_version": 1, "image": "mambaorg/micromamba:2.3.2", "digest": "sha256:" + "a" * 64}),
                encoding="utf-8",
            )
            build = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "env",
                "container-build",
                cwd=project,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            command = json.loads(build.stdout)["planned_steps"][0]["argv"]
            self.assertIn("--attest=type=sbom", command)
            self.assertIn("--attest=type=provenance,mode=max", command)
            self.assertIn("--output", command)
            self.assertIn("BASE_IMAGE=mambaorg/micromamba:2.3.2@sha256:" + "a" * 64, command)


    def test_provenance_redacts_command_logs_and_remote_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            run("git", "init", "-b", "main", cwd=project)
            run("git", "config", "user.name", "Test User", cwd=project)
            run("git", "config", "user.email", "test@example.invalid", cwd=project)
            run("git", "remote", "add", "origin", "https://user:ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456@github.com/example/repo.git", cwd=project)
            run("git", "add", ".", cwd=project)
            commit = run("git", "commit", "-m", "chore: initialize fixture", cwd=project)
            self.assertEqual(commit.returncode, 0, commit.stdout + commit.stderr)
            token = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
            proc = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "run",
                "--parameter",
                f"token={token}",
                "--",
                sys.executable,
                "-c",
                "import sys; print(sys.argv)",
                "--token",
                token,
                cwd=project,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            serialized = json.dumps(data)
            self.assertNotIn(token, serialized)
            self.assertGreaterEqual(data["redactions"]["command"], 1)
            self.assertGreaterEqual(data["redactions"]["parameters"], 1)
            self.assertGreaterEqual(data["redactions"]["stdout_stderr"], 1)
            self.assertNotIn("user:", data["git"]["remotes"][0]["url"])

    def test_strict_gate_requires_exact_run_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            run("git", "init", "-b", "main", cwd=project)
            run("git", "config", "user.name", "Test User", cwd=project)
            run("git", "config", "user.email", "test@example.invalid", cwd=project)
            run("git", "add", ".", cwd=project)
            commit = run("git", "commit", "-m", "chore: initialize fixture", cwd=project)
            self.assertEqual(commit.returncode, 0, commit.stdout + commit.stderr)
            gate = run(sys.executable, str(project / "tools" / "harnessctl.py"), "gate", "--strict", cwd=project)
            self.assertEqual(gate.returncode, 3, gate.stdout + gate.stderr)
            data = json.loads(gate.stdout)
            names = {item["name"] for item in data["blocking_failures"]}
            self.assertIn("exact_run_selected", names)

    def test_existing_destination_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "exists"
            destination.mkdir()
            proc = run(
                sys.executable,
                str(SCAFFOLD),
                "--name",
                "Example",
                "--slug",
                "example",
                "--description",
                "Example",
                "--destination",
                str(destination),
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("already exists", json.loads(proc.stdout)["error"])


    def test_generated_mcp_policy_self_tests_and_renders_tool_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = create_project(Path(temp))
            proc = run(
                sys.executable,
                str(project / "tools" / "harnessctl.py"),
                "mcp",
                "--profile",
                "local-readonly",
                "--self-test",
                "--confirm-project",
                str(project.resolve()),
                cwd=project,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ready"])
            self.assertTrue(data["self_tests"]["project_harness"]["passed"])
            rendered = data["rendered_config"]
            self.assertIn("enabled_tools", rendered)
            self.assertIn("default_tools_approval_mode", rendered)
            self.assertIn("startup_timeout_sec", rendered)
            self.assertIn("tool_timeout_sec", rendered)
            self.assertIn("required = true", rendered)


if __name__ == "__main__":
    unittest.main()
