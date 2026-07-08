from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "git-commit-conventions" / "scripts"
INSPECT = SCRIPTS / "inspect_repo.py"
PREPARE = SCRIPTS / "prepare_rewrite.py"
VERIFY = SCRIPTS / "verify_rewrite.py"
PUSH = SCRIPTS / "safe_push.py"


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        cwd=str(cwd) if cwd else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def git(repo: Path, *args: str) -> str:
    proc = run("git", "-C", str(repo), *args)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


class GitScriptTests(unittest.TestCase):
    def make_repo(self, base: Path) -> tuple[Path, Path]:
        repo = base / "repo"
        remote = base / "remote.git"
        repo.mkdir()
        git(repo, "init", "-b", "main")
        git(repo, "config", "user.name", "Test User")
        git(repo, "config", "user.email", "test@example.invalid")
        (repo / "file.txt").write_text("one\n", encoding="utf-8")
        git(repo, "add", "file.txt")
        git(repo, "commit", "-m", "feat: initial")
        run("git", "init", "--bare", str(remote))
        git(repo, "remote", "add", "testremote", str(remote))
        return repo, remote

    def safe_push(self, repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
        return run(sys.executable, str(PUSH), "--repo", str(repo), *extra)

    def test_inspection_is_local_and_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo, _ = self.make_repo(Path(temp))
            proc = run(sys.executable, str(INSPECT), "--repo", str(repo), "--cwd", str(repo))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertFalse(data["network_read_performed"])
            self.assertFalse(data["writes_performed"])
            self.assertEqual(data["branch"], "main")

    def test_first_push_and_fast_forward(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo, remote = self.make_repo(Path(temp))
            head1 = git(repo, "rev-parse", "HEAD")
            dry = self.safe_push(repo, "--remote", "testremote", "--branch", "main")
            self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
            self.assertEqual(json.loads(dry.stdout)["action"], "create")

            create = self.safe_push(
                repo,
                "--remote",
                "testremote",
                "--branch",
                "main",
                "--execute",
                "--confirm-ref",
                "refs/heads/main",
                "--confirm-head",
                head1,
            )
            self.assertEqual(create.returncode, 0, create.stdout + create.stderr)
            self.assertTrue(json.loads(create.stdout)["verified"])

            (repo / "file.txt").write_text("one\ntwo\n", encoding="utf-8")
            git(repo, "add", "file.txt")
            git(repo, "commit", "-m", "feat: add second line")
            head2 = git(repo, "rev-parse", "HEAD")
            update = self.safe_push(
                repo,
                "--remote",
                "testremote",
                "--branch",
                "main",
                "--execute",
                "--confirm-ref",
                "refs/heads/main",
                "--confirm-head",
                head2,
            )
            self.assertEqual(update.returncode, 0, update.stdout + update.stderr)
            self.assertEqual(json.loads(update.stdout)["action"], "fast-forward")
            remote_head = run("git", "--git-dir", str(remote), "rev-parse", "refs/heads/main").stdout.strip()
            self.assertEqual(remote_head, head2)

    def test_force_with_lease_and_stale_oid(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo, _ = self.make_repo(Path(temp))
            head1 = git(repo, "rev-parse", "HEAD")
            first = self.safe_push(
                repo,
                "--remote",
                "testremote",
                "--branch",
                "main",
                "--execute",
                "--confirm-ref",
                "refs/heads/main",
                "--confirm-head",
                head1,
            )
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)

            (repo / "file.txt").write_text("replacement\n", encoding="utf-8")
            git(repo, "add", "file.txt")
            git(repo, "commit", "--amend", "-m", "feat: rewritten initial")
            rewritten = git(repo, "rev-parse", "HEAD")

            stale = self.safe_push(
                repo,
                "--remote",
                "testremote",
                "--branch",
                "main",
                "--mode",
                "force-with-lease",
                "--expected-oid",
                "0" * 40,
                "--confirm-non-fast-forward",
            )
            self.assertNotEqual(stale.returncode, 0)

            forced = self.safe_push(
                repo,
                "--remote",
                "testremote",
                "--branch",
                "main",
                "--mode",
                "force-with-lease",
                "--expected-oid",
                head1,
                "--confirm-non-fast-forward",
                "--execute",
                "--confirm-ref",
                "refs/heads/main",
                "--confirm-head",
                rewritten,
            )
            self.assertEqual(forced.returncode, 0, forced.stdout + forced.stderr)
            self.assertTrue(json.loads(forced.stdout)["verified"])

    def test_prepare_rewrite_rejects_non_ancestor_base(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo, _ = self.make_repo(Path(temp))
            main_head = git(repo, "rev-parse", "HEAD")
            git(repo, "checkout", "--orphan", "unrelated")
            git(repo, "rm", "-rf", ".")
            (repo / "other.txt").write_text("other\n", encoding="utf-8")
            git(repo, "add", "other.txt")
            git(repo, "commit", "-m", "feat: unrelated root")
            unrelated = git(repo, "rev-parse", "HEAD")
            git(repo, "checkout", "main")
            self.assertEqual(git(repo, "rev-parse", "HEAD"), main_head)
            proc = run(
                sys.executable,
                str(PREPARE),
                "--repo",
                str(repo),
                "--base-ref",
                unrelated,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("not an ancestor", json.loads(proc.stdout)["error"])

    def test_dry_run_does_not_fetch_unknown_remote_object(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            repo, remote = self.make_repo(base)
            head = git(repo, "rev-parse", "HEAD")
            first = self.safe_push(
                repo,
                "--remote",
                "testremote",
                "--branch",
                "main",
                "--execute",
                "--confirm-ref",
                "refs/heads/main",
                "--confirm-head",
                head,
            )
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)

            other = base / "other clone"
            clone = run("git", "clone", "--branch", "main", str(remote), str(other))
            self.assertEqual(clone.returncode, 0, clone.stdout + clone.stderr)
            git(other, "config", "user.name", "Other User")
            git(other, "config", "user.email", "other@example.invalid")
            (other / "remote.txt").write_text("remote\n", encoding="utf-8")
            git(other, "add", "remote.txt")
            git(other, "commit", "-m", "feat: remote change")
            git(other, "push", "origin", "HEAD:main")
            remote_head = git(other, "rev-parse", "HEAD")
            self.assertNotEqual(
                run("git", "-C", str(repo), "cat-file", "-e", f"{remote_head}^{{commit}}").returncode,
                0,
            )
            refs_before = git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
            dry = self.safe_push(repo, "--remote", "testremote", "--branch", "main")
            self.assertEqual(dry.returncode, 4, dry.stdout + dry.stderr)
            data = json.loads(dry.stdout)
            self.assertTrue(data["requires_fetch"])
            self.assertFalse(data["local_metadata_write_performed"])
            refs_after = git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
            self.assertEqual(refs_before, refs_after)

    def test_prepare_and_verify_metadata_rewrite(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo, _ = self.make_repo(Path(temp))
            (repo / "file.txt").write_text("one\ntwo\n", encoding="utf-8")
            git(repo, "add", "file.txt")
            git(repo, "commit", "-m", "feat: add second line")
            base = git(repo, "rev-parse", "HEAD^")
            old_head = git(repo, "rev-parse", "HEAD")
            prepared = run(
                sys.executable,
                str(PREPARE),
                "--repo",
                str(repo),
                "--base-ref",
                base,
                "--execute",
                "--confirm-branch",
                "main",
            )
            self.assertEqual(prepared.returncode, 0, prepared.stdout + prepared.stderr)
            prep_data = json.loads(prepared.stdout)
            self.assertTrue(prep_data["recovery_created"])

            git(repo, "commit", "--amend", "-m", "feat: renamed initial")
            verify = run(
                sys.executable,
                str(VERIFY),
                "--repo",
                str(repo),
                "--old-base",
                base,
                "--old-head",
                old_head,
                "--new-head",
                "HEAD",
            )
            self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
            self.assertTrue(json.loads(verify.stdout)["passed"])


if __name__ == "__main__":
    unittest.main()
