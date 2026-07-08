#!/usr/bin/env python3
"""Create a governed, reproducible software or bioinformatics project; dry-run by default."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PACKAGE_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8", newline="\n")


def environment_yaml(profile: str, workflow: str) -> str:
    channels = ["conda-forge"]
    if profile == "bioinformatics":
        channels.append("bioconda")
    dependencies = [
        "python=3.12",
        "uv>=0.8,<1",
        "r-base=4.4",
        "r-renv>=1,<2",
        "conda-lock>=3,<4",
        "git>=2.40",
        "jq>=1.7",
    ]
    if workflow == "snakemake":
        dependencies.append("snakemake-minimal>=8,<10")
    elif workflow == "nextflow":
        dependencies.append("nextflow>=24,<26")
    if profile == "bioinformatics":
        dependencies.extend(["samtools>=1.20,<2", "seqkit>=2.8,<3", "multiqc>=1.25,<2"])
    return "channels:\n" + "\n".join(f"  - {item}" for item in channels) + "\ndependencies:\n" + "\n".join(
        f"  - {item}" for item in dependencies
    )


def release_config(package_name: str) -> str:
    data = {
        "packages": {
            ".": {
                "release-type": "simple",
                "extra-files": [
                    {"type": "generic", "path": "VERSION"},
                    {"type": "toml", "path": ".harness/project.toml", "jsonpath": "$.project.version"},
                    {"type": "toml", "path": "python/pyproject.toml", "jsonpath": "$.project.version"},
                    {"type": "generic", "path": f"python/src/{package_name}/__init__.py"},
                    {"type": "yaml", "path": "CITATION.cff", "jsonpath": "$.version"},
                ],
            }
        }
    }
    return json.dumps(data, indent=2)


def generated_files(name: str, slug: str, package_name: str, description: str, profile: str, workflow: str) -> dict[str, str]:
    files: dict[str, str] = {
        ".harness/project.toml": f'''[project]
name = {json.dumps(name)}
slug = {json.dumps(slug)}
version = "0.1.0"
profile = {json.dumps(profile)}
workflow = {json.dumps(workflow)}

[harness]
version = "1"
mcp_profile = "local-readonly"

[reproducibility]
strict_release = true
require_clean_git = true
require_successful_run = true
require_inputs = true
require_outputs = true
require_environment_restore = true
require_container_attestations = true

[environments]
conda_spec = "env/environment.yml"
conda_lock = "env/conda-lock.yml"
python_project = "python/pyproject.toml"
python_lock = "python/uv.lock"
r_project = "R"
r_lock = "R/renv.lock"
container_lock = "containers/base-image.lock.json"

[release]
mode = "release-please"
default_branch = "main"
''',
        ".harness/loop.toml": '''[inner_loop]
max_iterations = 3
max_seconds = 900
command_timeout_seconds = 300
repeated_failure_limit = 2
max_capture_bytes = 1048576
sandbox_max_bytes = 134217728
sandbox_max_files = 100000
sandbox_exclude_paths = [".git", ".harness/episodes", ".envs", ".venv", "provenance/runs", "provenance/reports", "results", "dist", "work", ".nextflow", "R/renv/library"]
verify = [
  ["python", "tools/harnessctl.py", "gate"],
  ["uv", "run", "--project", "python", "pytest", "-q", "python/tests"],
]

[outer_loop]
minimum_episode_count = 5
minimum_failure_occurrences = 2
require_pull_request = true
''',
        ".harness/roles.toml": '''[[roles]]
id = "planner"
write_paths = []

[[roles]]
id = "implementer"
write_paths = ["python/src", "R", "workflow"]

[[roles]]
id = "verifier"
write_paths = ["provenance/runs"]

[[roles]]
id = "provenance-auditor"
write_paths = ["provenance/reports"]

[[roles]]
id = "release-reviewer"
write_paths = []

[task_types]
implementation = ["planner", "implementer", "verifier"]
analysis = ["planner", "implementer", "verifier", "provenance-auditor"]
release = ["verifier", "provenance-auditor", "release-reviewer"]
''',
        ".harness/mcp.catalog.toml": '''[[servers]]
id = "project_harness"
enabled = true
transport = "stdio"
argv = ["{python}", "tools/project_mcp_server.py", "--project", "{project}"]
self_test_argv = ["{python}", "tools/project_mcp_server.py", "--project", "{project}", "--self-test"]
capabilities = ["project.inspect", "provenance.read", "episodes.read"]
risk = "read-only"
trust_source = "project-local"
source_path = "tools/project_mcp_server.py"
source_sha256 = "__PROJECT_MCP_SHA256__"
enabled_tools = ["inspect_project"]
disabled_tools = []
default_tools_approval_mode = "auto"
startup_timeout_sec = 10
tool_timeout_sec = 30
required = true
required_env = []

[[servers]]
id = "github_remote"
enabled = false
transport = "http"
url = "https://api.githubcopilot.com/mcp/"
capabilities = ["github.read", "github.write"]
risk = "external-write"
trust_source = "official-provider"
oauth_required = true
enabled_tools = ["search_repositories", "get_file_contents", "create_pull_request"]
default_tools_approval_mode = "prompt"
startup_timeout_sec = 10
tool_timeout_sec = 60
required = false
required_env = []
''',
        ".harness/mcp.profiles.toml": '''[profiles.default]
required_capabilities = ["project.inspect"]
max_risk = "read-only"
preferred_servers = ["project_harness"]
max_selected_servers = 4
require_self_test = true

[profiles.local-readonly]
required_capabilities = ["project.inspect", "provenance.read"]
max_risk = "read-only"
preferred_servers = ["project_harness"]
max_selected_servers = 4
require_self_test = true
''',
        "AGENTS.md": """# Project instructions

Use `.harness/project.toml` as the project contract. Run material analyses through provenance capture. Never fabricate lockfiles, checksums, test results, or data lineage. Self-correction produces bounded proposals and pull requests, not silent protected-branch changes. External-write MCP, publication, paid calls, and destructive operations require explicit authorization.
""",
        "README.md": f"""# {name}

{description}

- Profile: `{profile}`
- Workflow: `{workflow}`
- Initial version: `0.1.0`

Start with a dry-run inspection, then explicitly create and lock the local environments before the first push:

```text
python tools/harnessctl.py --help
python tools/harnessctl.py env inspect
python tools/harnessctl.py env bootstrap --execute --confirm-project /absolute/project/path
python tools/harnessctl.py env lock --execute --confirm-project /absolute/project/path
python tools/harnessctl.py plan --task-type analysis
python tools/harnessctl.py mcp --profile local-readonly --self-test --execute --confirm-project /absolute/project/path
python tools/bootstrap_github.py --repo OWNER/REPOSITORY
```

Commit the generated lock files before enabling frozen CI. Run material work through `python tools/harnessctl.py run ... -- <argv>` and inspect the generated provenance record. A release is blocked until real conda, Python, R, and container locks exist, tests pass, a traceable run exists, and the strict gate passes.
""",
        "CHANGELOG.md": "# Changelog\n\n## 0.1.0\n\n- Initial reproducible scaffold.\n",
        "VERSION": "0.1.0 # x-release-please-version",
        "CITATION.cff": f'''cff-version: 1.2.0
message: "If you use this project, cite the versioned release."
title: {json.dumps(name)}
version: 0.1.0
license: MIT
''',
        "LICENSE": """MIT License

Copyright (c) 2026 Project maintainers

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
""",
        ".gitignore": """.envs/
.venv/
R/renv/library/
__pycache__/
.pytest_cache/
.nextflow/
work/
.codex/config.toml
.harness/evidence/**
!.harness/evidence/.gitkeep
.harness/episodes/**
!.harness/episodes/.gitkeep
results/**
!results/.gitkeep
dist/**
!dist/.gitkeep
provenance/runs/**
!provenance/runs/.gitkeep
""",
        "env/environment.yml": environment_yaml(profile, workflow),
        "python/pyproject.toml": f'''[project]
name = {json.dumps(package_name.replace("_", "-"))}
version = "0.1.0"
description = {json.dumps(description)}
requires-python = ">=3.12,<3.13"
dependencies = ["mcp>=1,<2"]

[dependency-groups]
dev = ["pytest>=8,<9", "ruff>=0.12,<1"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.pytest.ini_options]
testpaths = ["tests"]
''',
        f"python/src/{package_name}/__init__.py": '__version__ = "0.1.0"  # x-release-please-version',
        f"python/src/{package_name}/main.py": 'def main() -> int:\n    print("reproducible project")\n    return 0',
        "python/tests/test_smoke.py": f"from {package_name}.main import main\n\ndef test_main():\n    assert main() == 0",
        "R/.Rprofile": 'if (file.exists("renv/activate.R")) source("renv/activate.R")',
        "R/bootstrap.R": '''args <- commandArgs(trailingOnly = FALSE)
file_arg <- args[grep("^--file=", args)]
if (length(file_arg) == 1) {
  script <- sub("^--file=", "", file_arg)
  setwd(dirname(normalizePath(script)))
}
options(repos = c(CRAN = "https://cloud.r-project.org"))
if (!requireNamespace("renv", quietly = TRUE)) install.packages("renv")
renv::consent(provided = TRUE)
if (!file.exists("renv.lock")) renv::init(bare = TRUE) else renv::restore(prompt = FALSE)
''',
        "R/analysis.R": 'set.seed(1)\nmessage("Reproducible R analysis")',
        "containers/Dockerfile": '''ARG BASE_IMAGE=mambaorg/micromamba:2.3.2
FROM ${BASE_IMAGE}
COPY --chown=$MAMBA_USER:$MAMBA_USER env/environment.yml /tmp/environment.yml
RUN micromamba install -y -n base -f /tmp/environment.yml && micromamba clean --all --yes
WORKDIR /workspace
''',
        "data/manifest.tsv": "id\turi\tsha256\tsize_bytes\tlicense\taccess_class",
        "data/README.md": "Do not commit protected raw data. Record stable identifiers, checksums, size, license, and access class.",
        "provenance/runs/.gitkeep": "",
        ".harness/evidence/.gitkeep": "",
        ".harness/episodes/.gitkeep": "",
        "provenance/reports/.gitkeep": "",
        "results/.gitkeep": "",
        "dist/.gitkeep": "",
        "release-please-config.json": release_config(package_name),
        ".release-please-manifest.json": json.dumps({".": "0.1.0"}, indent=2),
        ".github/dependabot.yml": '''version: 2
updates:
  - package-ecosystem: "github-actions"
    directory: "/"
    schedule:
      interval: "weekly"
  - package-ecosystem: "uv"
    directory: "/python"
    schedule:
      interval: "weekly"
''',
        ".github/workflows/ci.yml": r'''name: ci
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  python-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5 # v4.3.1
        with:
          fetch-depth: 0
      - uses: actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1 # v6.3.0
        with:
          python-version: "3.12"
      - uses: astral-sh/setup-uv@f98e06938123ccabd21905ea5d0069192241f9f1 # v8.3.1
      - run: uv sync --project python --frozen
      - run: uv run --project python pytest -q python/tests
      - run: python tools/harnessctl.py env inspect
      - run: python tools/harnessctl.py gate
''',
        ".github/workflows/release-pr.yml": r'''name: release-pr
on:
  push:
    branches: [main]
permissions:
  contents: write
  pull-requests: write
concurrency:
  group: release-pr-main
  cancel-in-progress: false
jobs:
  release-pr:
    runs-on: ubuntu-latest
    steps:
      - uses: googleapis/release-please-action@5c625bfb5d1ff62eadeeb3772007f7f66fdcf071 # v4.4.1
        with:
          skip-github-release: true
''',
        ".github/workflows/publish.yml": r'''name: publish
on:
  workflow_run:
    workflows: [ci]
    types: [completed]
permissions:
  contents: write
  id-token: write
  attestations: write
concurrency:
  group: publish-main
  cancel-in-progress: false
jobs:
  publish:
    if: >-
      github.event.workflow_run.conclusion == 'success' &&
      github.event.workflow_run.event == 'push' &&
      github.event.workflow_run.head_branch == 'main' &&
      github.event.workflow_run.head_repository.full_name == github.repository
    runs-on: [self-hosted, linux, reproducible]
    steps:
      - uses: actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5 # v4.3.1
        with:
          ref: ${{ github.event.workflow_run.head_sha }}
          fetch-depth: 0
      - name: Detect unpublished version
        id: version
        shell: bash
        run: |
          version=$(awk '{print $1}' VERSION)
          tag="v${version}"
          if git ls-remote --exit-code --tags origin "refs/tags/${tag}" >/dev/null 2>&1; then
            echo "publish=false" >> "$GITHUB_OUTPUT"
          else
            echo "publish=true" >> "$GITHUB_OUTPUT"
            echo "version=${version}" >> "$GITHUB_OUTPUT"
            echo "tag=${tag}" >> "$GITHUB_OUTPUT"
          fi
      - name: Restore all locked environments
        if: steps.version.outputs.publish == 'true'
        run: python tools/harnessctl.py env restore --execute --confirm-project "$GITHUB_WORKSPACE"
      - name: Build OCI image and verify attestations
        if: steps.version.outputs.publish == 'true'
        run: python tools/harnessctl.py env container-build --execute --confirm-project "$GITHUB_WORKSPACE"
      - name: Run release verification with provenance
        if: steps.version.outputs.publish == 'true'
        shell: bash
        run: |
          mkdir -p results provenance/reports dist
          python tools/harnessctl.py run \
            --input python \
            --output results/pytest.xml \
            --result-file .harness/evidence/release-run.json \
            -- micromamba run -p "$GITHUB_WORKSPACE/.envs/main" uv run --project python pytest -q python/tests --junitxml=results/pytest.xml
          run_id=$(python -c 'import json; print(json.load(open(".harness/evidence/release-run.json"))["run_id"])')
          python tools/harnessctl.py gate --strict --run-id "$run_id" --report provenance/reports/release-gate.json
          git archive --format=tar --prefix="${{ steps.version.outputs.tag }}/" HEAD | gzip -n > "dist/${{ steps.version.outputs.tag }}.tar.gz"
          python tools/harnessctl.py release-evidence \
            --run-id "$run_id" \
            --gate-report provenance/reports/release-gate.json \
            --artifact "dist/${{ steps.version.outputs.tag }}.tar.gz" \
            --output provenance/reports/release-evidence.json
          sha256sum dist/*.tar.gz provenance/runs/"$run_id"/run.json provenance/runs/"$run_id"/ro-crate-metadata.json provenance/reports/release-gate.json provenance/reports/release-evidence.json > dist/SHA256SUMS
      - uses: actions/attest-build-provenance@0f67c3f4856b2e3261c31976d6725780e5e4c373 # v4.1.1
        if: steps.version.outputs.publish == 'true' && vars.ENABLE_ATTESTATIONS == 'true'
        with:
          subject-path: dist/*.tar.gz
      - name: Create release only after all gates pass
        if: steps.version.outputs.publish == 'true'
        env:
          GH_TOKEN: ${{ github.token }}
        shell: bash
        run: |
          git tag -a "${{ steps.version.outputs.tag }}" -m "Release ${{ steps.version.outputs.tag }}" "${{ github.event.workflow_run.head_sha }}"
          git push origin "${{ steps.version.outputs.tag }}"
          gh release create "${{ steps.version.outputs.tag }}" \
            dist/*.tar.gz dist/SHA256SUMS \
            provenance/runs/*/run.json \
            provenance/runs/*/ro-crate-metadata.json \
            provenance/reports/release-gate.json \
            provenance/reports/release-evidence.json \
            --verify-tag \
            --title "${{ steps.version.outputs.tag }}" \
            --generate-notes
''',
    }
    if workflow == "snakemake":
        files["workflow/Snakefile"] = '''rule all:
    input: "results/example.txt"

rule example:
    output: "results/example.txt"
    shell: "echo reproducible > {output}"
'''
    elif workflow == "nextflow":
        files["workflow/main.nf"] = '''nextflow.enable.dsl = 2

process EXAMPLE {
  output:
  path "example.txt"
  script:
  """
  echo reproducible > example.txt
  """
}

workflow { EXAMPLE() }
'''
    return files


def copy_runtime(destination: Path) -> None:
    skill_dir = Path(__file__).resolve().parents[1]
    skills_dir = skill_dir.parent
    source_files = [
        skill_dir / "scripts" / "environment_manager.py",
        skill_dir / "scripts" / "provenance_run.py",
        skill_dir / "scripts" / "reproducibility_gate.py",
        skill_dir / "scripts" / "provenance_common.py",
        skill_dir / "scripts" / "release_evidence.py",
    ] + [
        skills_dir / "harness-loop-engineering" / "scripts" / name
        for name in [
            "runtime_security.py",
            "harness_common.py",
            "mcp_policy.py",
            "plan_harness.py",
            "mcp_orchestrator.py",
            "loop_runner.py",
            "analyze_episodes.py",
            "candidate_runner.py",
            "evaluation_runner.py",
            "promotion_gate.py",
            "project_mcp_server.py",
        ]
    ]
    for source in source_files:
        if not source.is_file():
            raise FileNotFoundError(source)
        target = destination / "tools" / "harness" / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    bootstrap_source = skill_dir.parents[1] / "tools" / "bootstrap_github.py"
    if not bootstrap_source.is_file():
        raise FileNotFoundError(bootstrap_source)
    shutil.copy2(bootstrap_source, destination / "tools" / "bootstrap_github.py")
    write(destination / "tools" / "harness" / "__init__.py", "")
    write(
        destination / "tools" / "harnessctl.py",
        '''#!/usr/bin/env python3
import os
import runpy
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT_ROOT)

COMMANDS = {
    "env": "environment_manager.py",
    "run": "provenance_run.py",
    "gate": "reproducibility_gate.py",
    "plan": "plan_harness.py",
    "mcp": "mcp_orchestrator.py",
    "loop": "loop_runner.py",
    "analyze": "analyze_episodes.py",
    "candidate": "candidate_runner.py",
    "evaluate": "evaluation_runner.py",
    "promote": "promotion_gate.py",
    "release-evidence": "release_evidence.py",
}
USAGE = "usage: harnessctl.py {" + "|".join(COMMANDS) + "} [args]"
if len(sys.argv) == 1 or sys.argv[1] in {"-h", "--help"}:
    print(USAGE)
    print("Use 'harnessctl.py <command> --help' for command-specific options.")
    raise SystemExit(0)
if sys.argv[1] not in COMMANDS:
    print(USAGE, file=sys.stderr)
    print(f"error: unknown command: {sys.argv[1]}", file=sys.stderr)
    raise SystemExit(2)
command = sys.argv.pop(1)
script_dir = Path(__file__).resolve().parent / "harness"
sys.path.insert(0, str(script_dir))
runpy.run_path(str(script_dir / COMMANDS[command]), run_name="__main__")
''',
    )
    write(
        destination / "tools" / "project_mcp_server.py",
        '''#!/usr/bin/env python3
import os
import runpy
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parents[1]
os.chdir(project_root)
script_dir = Path(__file__).resolve().parent / "harness"
sys.path.insert(0, str(script_dir))
runpy.run_path(str(script_dir / "project_mcp_server.py"), run_name="__main__")
''',
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--package")
    parser.add_argument("--description", required=True)
    parser.add_argument("--profile", choices=["generic", "bioinformatics"], default="generic")
    parser.add_argument("--workflow", choices=["none", "snakemake", "nextflow"], default="none")
    parser.add_argument("--destination", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-destination")
    args = parser.parse_args()

    try:
        if not SLUG_RE.fullmatch(args.slug):
            raise ValueError("Invalid portable slug")
        package_name = args.package or args.slug.replace("-", "_")
        if not PACKAGE_RE.fullmatch(package_name):
            raise ValueError("Invalid Python package name")
        destination = Path(args.destination).expanduser().resolve()
        if destination.exists():
            raise FileExistsError("Destination already exists; use a reviewed migration")
        file_map = generated_files(
            args.name,
            args.slug,
            package_name,
            args.description,
            args.profile,
            args.workflow,
        )
        result = {
            "schema_version": 1,
            "destination": str(destination),
            "profile": args.profile,
            "workflow": args.workflow,
            "locks_created": [],
            "locks_required": [
                "env/conda-lock.yml",
                "python/uv.lock",
                "R/renv.lock",
                "containers/base-image.lock.json",
            ],
            "dry_run": not args.execute,
            "created": False,
            "planned_files": sorted(file_map),
        }
        if args.execute:
            if args.confirm_destination != str(destination):
                raise ValueError("Exact destination confirmation required")
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = Path(tempfile.mkdtemp(prefix=f".{args.slug}.", dir=str(destination.parent)))
            try:
                for relative, content in file_map.items():
                    write(temporary / relative, content)
                copy_runtime(temporary)
                mcp_wrapper = temporary / "tools" / "project_mcp_server.py"
                catalog_path = temporary / ".harness" / "mcp.catalog.toml"
                catalog_path.write_text(
                    catalog_path.read_text(encoding="utf-8").replace(
                        "__PROJECT_MCP_SHA256__",
                        hashlib.sha256(mcp_wrapper.read_bytes()).hexdigest(),
                    ),
                    encoding="utf-8",
                    newline="\n",
                )
                temporary.rename(destination)
            except Exception:
                shutil.rmtree(temporary, ignore_errors=True)
                raise
            result.update(
                {
                    "dry_run": False,
                    "created": True,
                    "file_count": sum(1 for path in destination.rglob("*") if path.is_file()),
                }
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 1, "created": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
