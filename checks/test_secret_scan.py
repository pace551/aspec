#!/usr/bin/env python3
"""secret-scan.sh in tree mode scans tracked files as they are now, committed or not.

`gitleaks detect` reads commits only, so with gitleaks installed a key that was staged but
never committed passed the gate: the noncompliant fixture, whose setup.sh stages its files
without a commit, came back clean. The built-in fallback caught it. Every case here runs
under the fallback and, when gitleaks is installed, under gitleaks, and both must agree.
(test_check_contract.py runs SEC-SECRETS's contract and hostile trees under both as well.)
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hostile_tree import can_lock, clean_env, fake_aws_key, path_with, tree

ROOT = Path(__file__).resolve().parent.parent
SCAN = ROOT / "checks" / "secret-scan.sh"
FIXTURE = ROOT / "examples" / "noncompliant-fixture" / "setup.sh"
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
CLEAN = "KEY_ID = None\n"


def leak() -> str:
    return f'KEY_ID = "{fake_aws_key()}"\n'


class PathWithTests(unittest.TestCase):
    """hostile_tree.path_with, without depending on gitleaks being installed."""

    def test_adds_only_the_named_tool(self):
        with path_with("sh", "/nonexistent") as path:
            bindir, base = path.split(":", 1)
            self.assertEqual(base, "/nonexistent")
            self.assertEqual(sorted(p.name for p in Path(bindir).iterdir()), ["sh"])
            self.assertEqual(Path(bindir, "sh").resolve(), Path(shutil.which("sh")).resolve())

    def test_missing_tool_is_an_error(self):
        with self.assertRaises(FileNotFoundError), path_with("no-such-tool-aspec", SYSTEM_PATH):
            pass


class Cases:
    """The cases; a subclass picks the scanner by PATH."""

    path: str

    def scan(self, root: Path, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCAN)],
            cwd=root,
            env=clean_env(PATH=self.path, HOME=str(root.parent), **env),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def assertExit(self, root: Path, code: int, **env: str) -> None:  # noqa: N802
        proc = self.scan(root, **env)
        detail = f"exit {proc.returncode}\n{proc.stdout}\n{proc.stderr}"
        self.assertEqual(proc.returncode, code, detail)  # type: ignore[attr-defined]

    # ---- a key that isn't in any commit is still found ----------------------------------

    def test_noncompliant_fixture_is_found(self):
        # the reported case: setup.sh stages its files and never commits
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp, "badproj")
            subprocess.run(
                ["bash", str(FIXTURE), str(proj)],
                env=clean_env(),
                capture_output=True,
                check=True,
            )
            self.assertExit(proj, 1)

    def test_staged_never_committed_is_found(self):
        with tree() as t:
            t.write({"a.py": CLEAN}).commit()
            t.write({"src/app.py": leak()}).git("add", "src/app.py")
            self.assertExit(t.root, 1)

    def test_unstaged_edit_to_tracked_file_is_found(self):
        with tree() as t:
            t.write({"app.py": CLEAN}).commit()
            t.write({"app.py": leak()})
            self.assertExit(t.root, 1)

    def test_file_named_like_an_option_is_found(self):
        # a path is never read as a grep or tar option
        with tree() as t:
            t.write({"-e": leak(), "-C": CLEAN, "b.py": CLEAN}).commit()
            self.assertExit(t.root, 1)

    # ---- what isn't a finding ------------------------------------------------------------

    def test_clean_tree_passes(self):
        with tree() as t:
            t.write({"a.py": CLEAN}).commit()
            t.write({"b.py": CLEAN})
            self.assertExit(t.root, 0)

    def test_gitignored_file_is_not_scanned(self):
        # a local .env holds real values by design (SEC-SECRETS-02)
        with tree() as t:
            t.write({".gitignore": ".env\n", "a.py": CLEAN}).commit()
            t.write({".env": leak()})
            self.assertExit(t.root, 0)

    def test_tracked_file_deleted_from_work_tree_passes(self):
        with tree() as t:
            t.write({"a.py": CLEAN, "gone.py": CLEAN}).commit()
            (t.root / "gone.py").unlink()
            self.assertExit(t.root, 0)

    def test_outside_a_git_repo_passes(self):
        # nothing is tracked, so nothing is scanned (unchanged behavior, by decision)
        with tree() as t:
            t.write({"a.py": leak()})
            self.assertExit(t.root, 0)

    def test_repo_without_commits_passes_when_clean(self):
        with tree() as t:
            t.git("init", "-q")
            t.write({"a.py": CLEAN}).git("add", "-A")
            self.assertExit(t.root, 0)

    # ---- a scan that can't finish never passes -------------------------------------------

    def test_git_failing_to_list_files_is_incomplete(self):
        # e.g. CI's "dubious ownership" refusal, or here a corrupt index: an empty file list
        # must not read as a clean tree
        with tree() as t:
            t.write({"a.py": CLEAN}).commit()
            t.write({"a.py": leak()})  # only the work tree has it: history scans clean
            (t.root / ".git" / "index").write_bytes(b"not an index")
            self.assertExit(t.root, 2)

    @unittest.skipUnless(can_lock(), "root can read any directory")
    def test_unreadable_staged_file_is_incomplete(self):
        with tree() as t:
            t.write({"a.py": CLEAN}).commit()
            t.write({"new/app.py": leak()}).git("add", "-A")
            with t.locked("new"):
                self.assertExit(t.root, 2)


@unittest.skipIf(
    shutil.which("gitleaks", path=SYSTEM_PATH), "gitleaks on the system PATH: no fallback run"
)
class FallbackScanTests(Cases, unittest.TestCase):
    path = SYSTEM_PATH


@unittest.skipUnless(shutil.which("gitleaks"), "gitleaks not installed")
class GitleaksScanTests(Cases, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._path = path_with("gitleaks", SYSTEM_PATH)
        cls.path = cls._path.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._path.__exit__(None, None, None)

    def test_gitleaksignore_covers_the_work_tree_scan(self):
        # fingerprints are repo-relative (`path:rule:line`), as in this repo's own file
        with tree() as t:
            t.write({".gitleaksignore": "docs/key.md:aws-access-token:1\n"}).commit()
            t.write({"docs/key.md": leak()}).git("add", "-A")
            self.assertExit(t.root, 0)

    def test_commit_scoped_ignore_entry_waives_history_only(self):
        # the copy's findings are path:rule:line, which a sha:path:rule:line entry can't
        # match: history is clean, the working tree is not, and the scan says why
        with tree() as t:
            t.write({"app.py": leak()}).commit()
            sha = t.git("rev-parse", "HEAD").strip()
            t.write({".gitleaksignore": f"{sha}:app.py:aws-access-token:1\n"}).commit()
            proc = self.scan(t.root)
            history, work_tree = proc.stderr.split("secret-scan: working tree (gitleaks)")
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertIn("no leaks found", history)
            self.assertIn("leaks found: 1", work_tree)
            self.assertIn("Only path:rule:line waives", work_tree)
            # the path form alone waives both scans
            t.write({".gitleaksignore": "app.py:aws-access-token:1\n"}).commit()
            self.assertExit(t.root, 0)

    def test_relative_gitleaks_config_env_applies_to_the_work_tree(self):
        allow = '[extend]\nuseDefault = true\n[allowlist]\npaths = ["""fixtures/"""]\n'
        with tree() as t:
            t.write({"a.py": CLEAN}).commit()
            t.write({"local.toml": allow, "fixtures/key.py": leak()}).git("add", "fixtures")
            self.assertExit(t.root, 0, GITLEAKS_CONFIG="local.toml")

    def test_symlinked_gitleaks_config_applies_to_the_work_tree(self):
        # a link the copy can't resolve (target outside the repo), and one it can
        allow = '[extend]\nuseDefault = true\n[allowlist]\npaths = ["""fixtures/"""]\n'
        for target in ("outside", "inside"):
            with self.subTest(target=target), tree() as t:
                if target == "outside":
                    cfg = t.root.parent / "shared.toml"
                    cfg.write_text(allow)
                    link = Path("..", "shared.toml")
                else:
                    t.write({"cfg/gitleaks.toml": allow})
                    link = t.root / "cfg" / "gitleaks.toml"
                (t.root / ".gitleaks.toml").symlink_to(link)
                t.write({"a.py": CLEAN}).commit()
                t.write({"fixtures/key.py": leak()}).git("add", "-A")
                self.assertExit(t.root, 0)

    def test_unreadable_gitleaksignore_is_incomplete(self):
        if not can_lock():
            self.skipTest("root can read any file")
        with tree() as t:
            t.write({".gitleaksignore": "x:y:1\n", "a.py": CLEAN}).commit()
            (t.root / ".gitleaksignore").chmod(0)
            self.assertExit(t.root, 2)

    def test_broken_gitleaks_config_is_an_error_not_a_finding(self):
        with tree() as t:
            t.write({".gitleaks.toml": "[[rules]\n", "a.py": CLEAN}).commit()
            self.assertExit(t.root, 2)

    def test_history_is_still_scanned(self):
        # a key committed then deleted is still leaked (Constitution C1)
        with tree() as t:
            t.write({"app.py": leak()}).commit()
            t.write({"app.py": CLEAN}).commit()
            self.assertExit(t.root, 1)


if __name__ == "__main__":
    unittest.main()
