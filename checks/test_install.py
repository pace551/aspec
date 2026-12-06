#!/usr/bin/env python3
"""Tests for checks/install.sh against a throwaway HOME (never the real ~/.claude)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import pty
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "checks" / "install.sh"
HELPER = ROOT / "checks" / "install-files.py"

BEGIN = "<!-- ASPEC:BEGIN -->"
END = "<!-- ASPEC:END -->"
# sha256 of install-files.py POINTER; see test_pointer_text_change_keeps_the_old_text.
POINTER_SHA256 = "38bedae2e9e035c1c23d63b6eaf5442188c4acac4e02aa6fff3ec19c86f1e527"
HEADING = "# Global rules — ASPEC (Agent Safety, Performance, Enforcement & Compliance)"


def legacy_block(gov: str, heading: str = HEADING) -> str:
    """The unmarked pointer block that --global-claude wrote before the markers."""
    return f"""{heading}

Every task is governed by ASPEC at
`{gov}` (this file is its only always-on pointer).

1. The Constitution applies to every task, every tier: read
   `{gov}/constitution/CONSTITUTION.md` before substantive work.
2. Before any chunky task (multi-file change, new project, deploy, anything with side
   effects): run `/govern` to classify the tier and load the applicable standards.
3. Work is DONE only when `/verify-compliance` passes for the project's tier
   (Constitution C2). Never declare done while it fails.
4. In a repo with a `GOVERNANCE.md`, honor its pins, waivers, and approvals.
5. Governance friction (missing/wrong/heavy rule) → `/harvest-learnings`, never ad-hoc
   standard edits.
"""


def install(home: Path, *flags: str, stdin: str | None = "none\n") -> subprocess.CompletedProcess:
    """Run install.sh with HOME=home. stdin=None runs it with stdin at EOF (no input),
    the way CI, a scripted re-install, or `bash install.sh < /dev/null` does."""
    return subprocess.run(
        ["bash", str(INSTALL), *flags],
        input=stdin,
        stdin=subprocess.DEVNULL if stdin is None else None,
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )


def config(home: Path) -> dict:
    return json.loads((home / ".claude" / "aspec.json").read_text())


def write_config(home: Path, vault: str) -> None:
    (home / ".claude").mkdir(exist_ok=True)
    (home / ".claude" / "aspec.json").write_text(
        json.dumps({"governance_repo": str(ROOT), "obsidian_vault": vault})
    )


def claude_backups(home: Path) -> list[Path]:
    return sorted((home / ".claude").glob("CLAUDE.md.bak.*"))


class InstallTests(unittest.TestCase):
    def test_fresh_home_without_claude_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = install(home, "--hooks", "--global-claude")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["governance_repo"], str(ROOT))
            self.assertTrue((home / ".claude" / "skills" / "govern" / "SKILL.md").is_file())
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())
            settings = json.loads((home / ".claude" / "settings.json").read_text())
            self.assertIn("PreToolUse", settings["hooks"])
            self.assertEqual(list((home / ".claude").glob("settings.json.bak.*")), [])

    def test_existing_settings_are_backed_up_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude").mkdir()
            (home / ".claude" / "settings.json").write_text('{"model": "x"}\n')
            proc = install(home, "--hooks")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            settings = json.loads((home / ".claude" / "settings.json").read_text())
            self.assertEqual(settings["model"], "x")
            self.assertIn("SessionStart", settings["hooks"])
            self.assertEqual(len(list((home / ".claude").glob("settings.json.bak.*"))), 1)


class VaultTests(unittest.TestCase):
    """Bug: a stored `none` was re-prompted on every run, and with no input the prompt's
    `read` hit EOF and killed the script under `set -e` without a word."""

    def test_rerun_after_none_does_not_prompt_and_needs_no_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(install(home).returncode, 0)
            proc = install(home, stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("Vault path", proc.stdout)
            self.assertEqual(config(home)["obsidian_vault"], "none")

    def test_stored_existing_vault_is_kept_without_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            vault = home / "vault"
            vault.mkdir()
            write_config(home, str(vault))
            proc = install(home, stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("Vault path", proc.stdout)
            self.assertEqual(config(home)["obsidian_vault"], str(vault))

    def test_stored_tilde_path_from_older_installs_is_expanded(self):
        # Older versions stored the raw answer, so `~/notes` may be in aspec.json.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "notes").mkdir()
            write_config(home, "~/notes")
            proc = install(home, stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("Vault path", proc.stdout)
            self.assertEqual(config(home)["obsidian_vault"], str(home / "notes"))

    def test_stored_relative_path_is_asked_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "notes").mkdir()
            write_config(home, "notes")
            proc = install(home, stdin="none\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Vault path", proc.stdout)
            self.assertIn("not an absolute path", proc.stderr)
            self.assertNotIn("no longer exists", proc.stderr + proc.stdout)
            self.assertEqual(config(home)["obsidian_vault"], "none")

    def test_first_run_without_input_fails_naming_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = install(home, stdin=None)
            self.assertEqual(proc.returncode, 2, proc.stdout)
            self.assertIn("--vault", proc.stderr)
            self.assertFalse((home / ".claude" / "aspec.json").exists())
            self.assertFalse((home / ".claude" / "skills").exists())

    def test_stale_stored_path_without_input_fails_naming_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_config(home, str(home / "gone"))
            proc = install(home, stdin=None)
            self.assertEqual(proc.returncode, 2, proc.stdout)
            self.assertIn("--vault", proc.stderr)
            self.assertIn(str(home / "gone"), proc.stderr + proc.stdout)

    def test_stale_stored_path_is_reprompted(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_config(home, str(home / "gone"))
            proc = install(home, stdin="none\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Vault path", proc.stdout)
            self.assertEqual(config(home)["obsidian_vault"], "none")

    def test_vault_flag_none_without_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = install(home, "--vault", "none", stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("Vault path", proc.stdout)
            self.assertEqual(config(home)["obsidian_vault"], "none")

    def test_vault_flag_path_overrides_stored_and_reaches_skills(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            vault = home / "vault"
            vault.mkdir()
            write_config(home, "none")
            proc = install(home, f"--vault={vault}", stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["obsidian_vault"], str(vault))
            skill = (home / ".claude" / "skills" / "harvest-learnings" / "SKILL.md").read_text()
            self.assertIn(f"{vault}/Inbox", skill)

    def test_vault_flag_relative_path_is_stored_absolute(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            (home / "vault").mkdir()
            proc = subprocess.run(
                ["bash", str(INSTALL), "--vault", "vault"],
                stdin=subprocess.DEVNULL,
                cwd=home,
                env={**os.environ, "HOME": str(home)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["obsidian_vault"], str(home / "vault"))

    def test_vault_flag_missing_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = install(home, "--vault", str(home / "nope"), stdin=None)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--vault", proc.stderr)
            self.assertFalse((home / ".claude" / "aspec.json").exists())

    def test_symlink_then_dotdot_stores_the_directory_that_was_checked(self):
        # [ -d ] follows the symlink before `..`; a logical cd would not.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "mnt" / "notes" / "work").mkdir(parents=True)
            (home / "mnt" / "notes" / "Personal").mkdir()
            (home / "vaults" / "Personal").mkdir(parents=True)
            (home / "vaults" / "current").symlink_to(home / "mnt" / "notes" / "work")
            proc = install(home, "--vault", f"{home}/vaults/current/../Personal", stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            stored = Path(config(home)["obsidian_vault"])
            self.assertEqual(stored.resolve(), (home / "mnt" / "notes" / "Personal").resolve())

    def test_symlinked_vault_keeps_its_symlink_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "real-vault").mkdir()
            (home / "Obsidian").symlink_to(home / "real-vault")
            proc = install(home, "--vault", str(home / "Obsidian"), stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["obsidian_vault"], str(home / "Obsidian"))

    @unittest.skipIf(os.geteuid() == 0, "root can enter any directory")
    def test_vault_flag_directory_that_cannot_be_entered_names_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            locked = home / "locked"
            locked.mkdir(mode=0o600)
            try:
                proc = install(home, "--vault", str(locked), stdin=None)
            finally:
                locked.chmod(0o700)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--vault", proc.stderr)

    def test_vault_flag_without_value_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for flags in (["--vault"], ["--vault="]):
                proc = install(home, *flags, stdin=None)
                self.assertEqual(proc.returncode, 2, flags)
                self.assertIn("--vault", proc.stderr)

    def test_piped_answer_that_is_not_a_directory_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            proc = install(home, stdin=f"{home}/nope\n")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--vault", proc.stderr)
            self.assertFalse((home / ".claude" / "aspec.json").exists())

    def test_terminal_answer_that_is_not_a_directory_is_asked_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            primary, secondary = pty.openpty()
            try:
                os.write(primary, f"{home}/nope\nnone\n".encode())
                proc = subprocess.run(
                    ["bash", str(INSTALL)],
                    stdin=secondary,
                    env={**os.environ, "HOME": str(home)},
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
            finally:
                os.close(secondary)
                os.close(primary)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("not a directory", proc.stderr)
            self.assertEqual(proc.stdout.count("Vault path"), 2)
            self.assertEqual(config(home)["obsidian_vault"], "none")

    def test_blank_answer_uses_the_default_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            default = home / "Documents" / "Obsidian" / "Personal"
            default.mkdir(parents=True)
            proc = install(home, stdin="\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["obsidian_vault"], str(default))

    def test_tilde_answer_is_expanded(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "notes").mkdir()
            proc = install(home, stdin="~/notes\n")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["obsidian_vault"], str(home / "notes"))

    def test_home_with_a_quote_reads_its_config(self):
        # The config was read by interpolating its path into Python source: a quote in
        # HOME broke the read, so the stored answer was lost and re-prompted.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "it's"
            home.mkdir()
            self.assertEqual(install(home, "--vault", "none").returncode, 0)
            proc = install(home, stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(config(home)["obsidian_vault"], "none")

    def test_vault_path_with_sed_metacharacters_is_rendered_verbatim(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            vault = home / "a|b&c\\d"
            vault.mkdir()
            proc = install(home, "--vault", str(vault), stdin=None)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            skill = (home / ".claude" / "skills" / "harvest-learnings" / "SKILL.md").read_text()
            self.assertIn(f"{vault}/Inbox", skill)
            govern = (home / ".claude" / "skills" / "govern" / "SKILL.md").read_text()
            self.assertIn(f"{ROOT}/checks/select-standards.py", govern)
            self.assertNotIn("$GOV", govern)


class GlobalClaudeTests(unittest.TestCase):
    """Bug: --global-claude replaced the whole ~/.claude/CLAUDE.md, with no backup,
    whenever it mentioned ASPEC. It must manage only its own marked block."""

    def run_claude(self, home: Path) -> subprocess.CompletedProcess:
        proc = install(home, "--global-claude", "--vault", "none", stdin=None)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc

    def target(self, home: Path) -> Path:
        return home / ".claude" / "CLAUDE.md"

    def seed(self, home: Path, text: str) -> None:
        (home / ".claude").mkdir(exist_ok=True)
        self.target(home).write_text(text)

    def assert_one_current_block(self, text: str) -> None:
        self.assertEqual(text.count(BEGIN), 1, text)
        self.assertEqual(text.count(END), 1, text)
        self.assertEqual(text.count(HEADING), 1, text)
        self.assertIn(f"`{ROOT}/constitution/CONSTITUTION.md`", text)

    def test_no_file_creates_the_marked_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.run_claude(home)
            text = self.target(home).read_text()
            self.assert_one_current_block(text)
            self.assertTrue(text.startswith(BEGIN))
            self.assertEqual(claude_backups(home), [])

    def test_foreign_file_without_aspec_gets_the_block_appended(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            mine = "# My rules\n\nAlways use tabs.\n"
            self.seed(home, mine)
            self.run_claude(home)
            text = self.target(home).read_text()
            self.assertTrue(text.startswith(mine), text)
            self.assert_one_current_block(text)
            [backup] = claude_backups(home)
            self.assertEqual(backup.read_text(), mine)

    def test_foreign_file_mentioning_aspec_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            mine = "# My rules\n\nI keep ASPEC notes elsewhere; governance framework too.\n"
            self.seed(home, mine)
            self.run_claude(home)
            text = self.target(home).read_text()
            self.assertTrue(text.startswith(mine), text)
            self.assert_one_current_block(text)
            [backup] = claude_backups(home)
            self.assertEqual(backup.read_text(), mine)

    def test_legacy_block_is_replaced_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            before, after = "# Mine\n\nfirst\n\n", "\n## Also mine\n\nlast\n"
            original = before + legacy_block("~/Dev/old/governance") + after
            self.seed(home, original)
            self.run_claude(home)
            text = self.target(home).read_text()
            self.assertTrue(text.startswith(before + BEGIN), text)
            self.assertTrue(text.endswith(END + "\n" + after), text)
            self.assert_one_current_block(text)
            self.assertNotIn("~/Dev/old/governance", text)
            [backup] = claude_backups(home)
            self.assertEqual(backup.read_text(), original)

    def test_legacy_only_file_is_migrated(self):
        # The shape of every existing install: the file is exactly the old block.
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.seed(home, legacy_block(str(ROOT)))
            self.run_claude(home)
            text = self.target(home).read_text()
            self.assert_one_current_block(text)
            self.assertTrue(text.startswith(BEGIN), text)
            self.assertEqual(len(claude_backups(home)), 1)

    def test_marked_block_is_replaced_between_markers_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            before, after = "# Mine\n\n", "\nkeep me\n"
            stale = f"{BEGIN}\n{legacy_block('/old/clone')}{END}\n"
            self.seed(home, before + stale + after)
            self.run_claude(home)
            text = self.target(home).read_text()
            self.assertTrue(text.startswith(before + BEGIN), text)
            self.assertTrue(text.endswith(END + "\n" + after), text)
            self.assert_one_current_block(text)
            self.assertNotIn("/old/clone", text)
            self.assertEqual(len(claude_backups(home)), 1)

    def test_rerun_is_idempotent_and_makes_no_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.seed(home, "# Mine\n")
            self.run_claude(home)
            first = self.target(home).read_text()
            backups = claude_backups(home)
            self.assertEqual(len(backups), 1)
            proc = self.run_claude(home)
            self.assertEqual(self.target(home).read_text(), first)
            self.assertEqual(claude_backups(home), backups)
            self.assertIn("up to date", proc.stdout)

    def test_malformed_markers_are_refused_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            broken = f"# Mine\n{BEGIN}\nhalf a block\n"
            self.seed(home, broken)
            proc = install(home, "--global-claude", "--vault", "none", stdin=None)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("CLAUDE.md", proc.stderr)
            self.assertEqual(self.target(home).read_text(), broken)
            self.assertEqual(claude_backups(home), [])

    def test_refusal_still_wires_hooks_then_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            broken = f"{BEGIN}\nhalf a block\n"
            self.seed(home, broken)
            proc = install(home, "--global-claude", "--hooks", "--vault", "none", stdin=None)
            self.assertEqual(proc.returncode, 1, proc.stdout)
            settings = json.loads((home / ".claude" / "settings.json").read_text())
            self.assertIn("PreToolUse", settings["hooks"])
            self.assertEqual(self.target(home).read_text(), broken)
            self.assertNotIn("install.sh: done", proc.stdout)

    def test_symlinked_file_is_written_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude").mkdir()
            real = home / "dotfiles-CLAUDE.md"
            real.write_text("# Mine\n")
            self.target(home).symlink_to(real)
            self.run_claude(home)
            self.assertTrue(self.target(home).is_symlink())
            self.assert_one_current_block(real.read_text())


def load_helper():
    spec = importlib.util.spec_from_file_location("install_files", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MergeUnitTests(unittest.TestCase):
    """The pure merge rules behind `install-files.py claude-md`."""

    @classmethod
    def setUpClass(cls):
        cls.h = load_helper()
        cls.block = cls.h.pointer_block("/clone")

    def test_block_is_wrapped_in_markers(self):
        self.assertTrue(self.block.startswith(BEGIN + "\n"))
        self.assertTrue(self.block.endswith(END + "\n"))
        self.assertIn("`/clone/constitution/CONSTITUTION.md`", self.block)

    def test_none_and_empty(self):
        self.assertEqual(self.h.merge(None, self.block), self.block)
        self.assertEqual(self.h.merge("", self.block), self.block)

    def test_append_adds_a_newline_and_blank_line(self):
        self.assertEqual(self.h.merge("mine", self.block), "mine\n\n" + self.block)
        self.assertEqual(self.h.merge("mine\n", self.block), "mine\n\n" + self.block)

    def test_current_block_is_a_fixed_point(self):
        once = self.h.merge("mine\n", self.block)
        self.assertEqual(self.h.merge(once, self.block), once)

    def test_pre_rebrand_legacy_heading_is_migrated(self):
        # The block as 03654c3 wrote it, before the ASPEC rename.
        old = legacy_block("/old", heading="# Global rules — governance framework").replace(
            "governed by ASPEC at", "governed by the personal governance framework at"
        )
        self.assertEqual(self.h.merge("x\n\n" + old, self.block), "x\n\n" + self.block)

    def test_legacy_block_with_no_trailing_newline(self):
        self.assertEqual(self.h.merge(legacy_block("/old").rstrip("\n"), self.block), self.block)

    def test_following_the_legacy_refusal_advice_works(self):
        edited = "# mine\n\n" + legacy_block("/a").replace("2. Before", "My notes.\n\n2. Before")
        with self.assertRaisesRegex(ValueError, "put the block back") as cm:
            self.h.merge(edited, self.block)
        self.assertNotIn("around it", str(cm.exception))  # marking it would be refused too
        restored = "# mine\n\n" + legacy_block("/a")
        self.assertEqual(self.h.merge(restored, self.block), "# mine\n\n" + self.block)
        deleted = "# mine\n"
        self.assertEqual(self.h.merge(deleted, self.block), "# mine\n\n" + self.block)

    def test_a_legacy_heading_shown_as_an_example_does_not_block_migration(self):
        example = f"```\n{HEADING}\n```\n\n"
        merged = self.h.merge(example + legacy_block("/old"), self.block)
        self.assertEqual(merged, example + self.block)

    def test_a_clone_path_the_pointer_cannot_quote_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "CLAUDE.md"
            target.write_text("# mine\n")
            for gov in ("/home/a`b/aspec", "/home/a\nb/aspec"):
                err = io.StringIO()
                with self.subTest(gov), contextlib.redirect_stderr(err):
                    self.assertEqual(self.h.claude_md(target, gov), 1)
                    self.assertIn("Move the clone", err.getvalue())
                    self.assertEqual(target.read_text(), "# mine\n")

    def test_legacy_block_with_the_users_own_lines_is_refused(self):
        # The README once said to paste the block by hand, so it may have been edited:
        # replacing heading..item 5 would delete the user's lines in between.
        own_notes = legacy_block("/a").replace("2. Before", "My own notes.\n\n2. Before")
        own_item5 = legacy_block("/a").split("5. ")[0] + "5. my own item\n"
        for name, text in {"notes": own_notes, "item 5": own_item5}.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.h.merge(text, self.block)

    def test_legacy_block_with_trailing_slash_and_tilde_paths_is_migrated(self):
        # The shape of a hand-pasted block: `~/x/governance/` then `~/x/governance/constitution`
        old = legacy_block("~/x/governance").replace(
            "`~/x/governance` (this", "`~/x/governance/` (this"
        )
        merged = self.h.merge("a\n\n" + old + "\nb\n", self.block)
        self.assertEqual(merged, f"a\n\n{self.block}\nb\n")

    def test_crlf_file_keeps_its_line_endings(self):
        out = self.h.merge("# mine\r\nline\r\n", self.block)
        self.assertTrue(out.startswith("# mine\r\nline\r\n\r\n"), repr(out[:30]))
        self.assertNotIn("\n", out.replace("\r\n", ""))
        self.assertEqual(self.h.merge(out, self.block), out)
        legacy = legacy_block("/old").replace("\n", "\r\n")
        self.assertEqual(self.h.merge(legacy, self.block), self.block.replace("\n", "\r\n"))

    def test_crlf_file_round_trips_through_claude_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "CLAUDE.md"
            target.write_bytes(b"# mine\r\n")
            self.assertEqual(self.h.claude_md(target, "/clone"), 0)
            expected = b"# mine\r\n\r\n<!-- ASPEC:BEGIN -->\r\n"
            self.assertTrue(target.read_bytes().startswith(expected))

    def test_skill_does_not_overwrite_its_own_source_through_a_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp) / "clone" / "skills" / "govern"
            src_dir.mkdir(parents=True)
            src = src_dir / "SKILL.md"
            src.write_text("run $GOV/x\n")
            installed = Path(tmp) / "home-skills-govern"
            installed.symlink_to(src_dir)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(self.h.skill(src, installed / "SKILL.md", "/g", "none"), 0)
            self.assertEqual(src.read_text(), "run $GOV/x\n")
            self.assertIn("skipped", err.getvalue())
            self.assertNotIn("installed", out.getvalue())

    def test_bom_is_kept_and_does_not_hide_the_block(self):
        bom = "\ufeff"
        self.assertEqual(self.h.merge(bom + legacy_block("/old"), self.block), bom + self.block)
        marked = bom + self.block + "mine\n"
        self.assertEqual(self.h.merge(marked, self.block), marked)

    def test_markers_around_anything_but_the_block_are_refused_untouched(self):
        # Every example Devin Review and /code-review raised against the Markdown scanner
        # this replaced: markers shown in a fence, <pre>, comment or list are refused, so
        # the user's example can't be overwritten however the Markdown reads.
        cases = {
            "fence": f"# Notes\n\n```md\n{BEGIN}\nexample\n{END}\n```\n",
            "pre": f"<pre>\n{BEGIN}\nExample text for my team\n{END}\n</pre>\n",
            "ordered item 2 after a paragraph": (
                f"Notes\n2. ```sh\n\n   ```\n{BEGIN}\nkeep this example\n{END}\n```\n"
            ),
            "list fence then example": f"- ```sh\n  echo\n  ```\n\n```\n{BEGIN}\nx\n{END}\n```\n",
            "lone marker in a fence": f"```\n{BEGIN}\n```\n",
            "edited block": self.h.pointer_block("/old").replace("5. ", "My note.\n5. "),
        }
        for name, doc in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.h.merge(doc, self.block)

    def test_the_block_is_found_whatever_markdown_surrounds_it(self):
        # No Markdown reading: an unclosed comment in a list, a fence on a list item, a
        # <pre> or an unclosed fence before the block can't hide it.
        old = self.h.pointer_block("/old")
        for before in (
            "- Notes\n\n  <!-- draft note\n  private\n\n# Main notes\n",
            "- ```sh\n  echo hello\n",
            "<!--\n<pre>\n-->\n",
            "# mine\n```sh\necho hello\n",
        ):
            with self.subTest(before):
                out = self.h.merge(before + old + "after\n", self.block)
                self.assertEqual(out, before + self.block + "after\n")
                self.assertEqual(self.h.merge(out, self.block), out)

    def test_appending_to_any_file_is_a_fixed_point(self):
        for doc in ("# mine\n```sh\necho hello\n", "<pre>\nexample\n", "x\n<!--\nnote\n"):
            with self.subTest(doc):
                out = self.h.merge(doc, self.block)
                self.assertEqual(out, doc + "\n" + self.block)
                self.assertEqual(self.h.merge(out, self.block), out)
                self.assertEqual(out.count(BEGIN), 1)

    def test_two_copies_of_the_block_are_refused(self):
        twice = self.h.pointer_block("/a") + "\n" + self.h.pointer_block("/b")
        with self.assertRaises(ValueError):
            self.h.merge(twice, self.block)

    def test_a_marker_mid_line_is_text(self):
        # U+2028, a form feed or \x85 is not a Markdown line break.
        for sep in (" ", "\x0c", "\x85"):
            with self.subTest(repr(sep)):
                doc = f"see the example{sep}{BEGIN}\n"
                self.assertEqual(self.h.merge(doc, self.block), doc + "\n" + self.block)

    def test_pointer_text_change_keeps_the_old_text(self):
        # Changing POINTER without adding the old text to MARKED_POINTERS would make every
        # block installed before the change a refusal. Update the hash only after that.
        import hashlib

        digest = hashlib.sha256(self.h.POINTER.encode()).hexdigest()
        self.assertEqual(digest, POINTER_SHA256, "add the old POINTER to MARKED_POINTERS")
        self.assertIn(self.h.POINTER, self.h.MARKED_POINTERS)

    def test_refusals_name_their_own_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "CLAUDE.md"
            for content, hint in (
                (f"{BEGIN}\nmine\n{END}\n".encode(), "put the block back"),
                (b"\xff\xfe not utf-8\n", "Save it as UTF-8"),
            ):
                target.write_bytes(content)
                err = io.StringIO()
                with self.subTest(hint), contextlib.redirect_stderr(err):
                    self.assertEqual(self.h.claude_md(target, "/clone"), 1)
                    self.assertIn(hint, err.getvalue())
                    self.assertEqual(target.read_bytes(), content)

    def test_a_stray_crlf_does_not_make_the_block_crlf(self):
        out = self.h.merge("a\nb\r\nc\nd\n", self.block)
        self.assertEqual(out, "a\nb\r\nc\nd\n\n" + self.block)

    def test_unreadable_target_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "CLAUDE.md"
            target.mkdir()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(self.h.claude_md(target, "/clone"), 1)
            self.assertIn("not changing", err.getvalue())

    @unittest.skipIf(os.geteuid() == 0, "root can write a read-only file")
    def test_failed_write_names_the_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "CLAUDE.md"
            target.write_text("# mine\n")
            target.chmod(0o444)
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.h.claude_md(target, "/clone"), 1)
            [backup] = Path(tmp).glob("CLAUDE.md.bak.*")
            self.assertIn(str(backup), err.getvalue())
            self.assertEqual(target.read_text(), "# mine\n")

    def test_refusals(self):
        cases = {
            "end before begin": f"{END}\n{BEGIN}\n",
            "two begins": f"{BEGIN}\n{END}\n{BEGIN}\n{END}\n",
            "end only": f"x\n{END}\n",
            "two legacy blocks": legacy_block("/a") + "\n" + legacy_block("/b"),
            "legacy heading without item 5": HEADING + "\n\nsomething else\n",
            "legacy heading cut by a heading": HEADING + "\n\n# Other\n5. x\n",
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.h.merge(text, self.block)

    def test_render_replaces_placeholders_once(self):
        out = self.h.render("$GOV|$VAULT|$INBOX|$GOVERNANCE_DIR", gov="/g$VAULT", vault="v&\\1")
        self.assertEqual(out, "/g$VAULT|v&\\1|v&\\1/Inbox|$GOVERNANCE_DIR")


if __name__ == "__main__":
    unittest.main()
