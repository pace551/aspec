#!/usr/bin/env python3
"""install-files.py — the file writes behind checks/install.sh.

  install-files.py skill SRC DST GOV VAULT   render a skill template into DST
  install-files.py claude-md TARGET GOV      put the ASPEC pointer block in TARGET

Paths travel as argv, never through sed or shell-built source code, so a clone or vault
path holding `|`, `&`, `\\` or a quote is written verbatim.

claude-md replaces only the pointer block install.sh wrote, between the ASPEC markers
or (from earlier versions) unmarked, and only while its text is what install wrote apart
from the path; it leaves the rest of the file alone. Markers around anything else are
refused, not overwritten. A file with neither gets the block appended. Any change is
preceded by a timestamped backup (TARGET.bak.YYYYmmddHHMMSS, as --hooks does for
settings.json); a file that is already current is not touched.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import time
from pathlib import Path

BEGIN = "<!-- ASPEC:BEGIN -->"
END = "<!-- ASPEC:END -->"

POINTER = """\
# Global rules — ASPEC (Agent Safety, Performance, Enforcement & Compliance)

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

# The unmarked block earlier install.sh versions wrote: the current text, and the text from
# before the ASPEC rename. The README also had users paste it by hand, so only the path
# may differ; anything else in it may be the user's own and is never replaced.
_PRE_RENAME = POINTER.replace(
    "ASPEC (Agent Safety, Performance, Enforcement & Compliance)", "governance framework"
).replace("governed by ASPEC at", "governed by the personal governance framework at")
LEGACY_HEADINGS = tuple(t.splitlines()[0] for t in (POINTER, _PRE_RENAME))


def _body(template: str) -> str:
    """A pattern for the template's lines, any path in place of {gov}: the README had users
    paste the block by hand, so a `~/...` or slash-ended path is the same block."""
    return r"\r?\n".join(
        re.escape(line).replace(re.escape("{gov}"), r"[^`\r\n]+") + r"[ \t]*"
        for line in template.splitlines()
    )


_EOL = r"(?:\r?\n|\Z)"
LEGACY_PATTERNS = tuple(re.compile(_body(t) + _EOL) for t in (POINTER, _PRE_RENAME))

# Every POINTER text install.sh has written between the markers, oldest first. When
# POINTER changes, add its old text here: a marked block is replaced only when it holds
# one of these, so without it every block installed before the change is refused.
# (test_pointer_text_change_keeps_the_old_text fails until this is done.)
MARKED_POINTERS = (POINTER,)
MARKED_PATTERNS = tuple(
    re.compile(rf"^{re.escape(BEGIN)}[ \t]*\r?\n{_body(t)}\r?\n{re.escape(END)}[ \t]*{_EOL}", re.M)
    for t in MARKED_POINTERS
)
_MARKER_LINE = re.compile(rf"^(?:{re.escape(BEGIN)}|{re.escape(END)})[ \t]*\r?$", re.M)
_LEGACY_HEADING = re.compile(
    "^(?:" + "|".join(re.escape(h) for h in LEGACY_HEADINGS) + r")[ \t]*\r?$", re.M
)

# Exact tokens only: `$GOVERNANCE_DIR` in a skill is a runtime variable, not `$GOV`.
PLACEHOLDER_RE = re.compile(r"\$(GOV|VAULT|INBOX)(?![A-Za-z0-9_])")


def render(template: str, gov: str, vault: str) -> str:
    """One pass over the template, so a value that itself contains `$VAULT` is not
    substituted again."""
    values = {"GOV": gov, "VAULT": vault, "INBOX": f"{vault}/Inbox"}
    return PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], template)


def pointer_block(gov: str) -> str:
    return f"{BEGIN}\n{POINTER.format(gov=gov)}{END}\n"


def _legacy_span(text: str) -> tuple[int, int] | None:
    """[start, end) of the unmarked legacy block, None when there is none. Raises when a
    legacy heading is there but what follows isn't the block install.sh wrote."""
    starts = [m.start() for m in _LEGACY_HEADING.finditer(text)]
    found = [m.span() for s in starts for p in LEGACY_PATTERNS if (m := p.match(text, s))]
    if len(found) > 1:
        raise ValueError("it holds more than one unmarked ASPEC pointer block; delete all but one")
    if found:  # a heading that doesn't start the block (an example, an edited copy) stays
        return found[0]
    if starts:
        raise ValueError(
            "it has an unmarked ASPEC pointer block that differs from the one install.sh "
            "wrote (edited, or the heading shown as an example); put the block back as "
            "install wrote it, or delete it, and install adds a new one"
        )
    return None


def merge(existing: str | None, block: str) -> str:
    """The new file text: `block` in place of the block install.sh wrote (marked or
    legacy), else appended.

    Only text install.sh wrote itself, apart from the path, is ever replaced, wherever it
    sits in the file. Anything else between the markers (a block edited by hand, or the
    markers shown in an example) is refused, never overwritten: no reading of the
    Markdown around it can then put the user's own text at risk."""
    # A byte-order mark would hide a first-line heading or marker; keep it, outside.
    bom = "\ufeff" if existing and existing.startswith("\ufeff") else ""
    existing = existing[len(bom) :] if existing else ""
    if not existing:
        return bom + block
    # The block takes the file's usual line ending, so a CRLF file stays CRLF.
    crlf = existing.count("\r\n")
    nl = "\r\n" if crlf > existing.count("\n") - crlf else "\n"
    block = block.replace("\n", nl)
    found = [m.span() for p in MARKED_PATTERNS for m in p.finditer(existing)]
    if len(found) > 1:
        raise ValueError("it holds more than one ASPEC block; delete all but one")
    if found:
        start, end = found[0]
    elif _MARKER_LINE.search(existing):
        raise ValueError(
            f"it has {BEGIN} / {END} lines, but not around the block install.sh wrote "
            "(an edited block, or the markers shown as an example); put the block back as "
            "install wrote it, or delete those lines"
        )
    elif span := _legacy_span(existing):
        start, end = span
    else:
        sep = nl if existing.endswith("\n") else nl + nl
        return bom + existing + sep + block
    return bom + existing[:start] + block + existing[end:]


def backup_path(target: Path) -> Path:
    stamp = time.strftime("%Y%m%d%H%M%S")
    candidate = target.with_name(f"{target.name}.bak.{stamp}")
    n = 1
    while candidate.exists() or candidate.is_symlink():
        candidate = target.with_name(f"{target.name}.bak.{stamp}.{n}")
        n += 1
    return candidate


def claude_md(target: Path, gov: str) -> int:
    # The pointer quotes the path in backticks, one per line: a path holding a backtick or
    # a line break can't be quoted, and the next run couldn't find the block it wrote.
    if re.search(r"[`\r\n]", gov):
        print(
            f"install.sh: not changing {target}: the clone path {gov!r} holds a backtick or "
            "a line break, which the pointer block can't quote.",
            file=sys.stderr,
        )
        print("  Move the clone to a path without one, then re-run.", file=sys.stderr)
        return 1
    try:
        existing = None
        if target.exists():
            with open(target, encoding="utf-8", newline="") as f:  # newline="": keep \r\n
                existing = f.read()
        updated = merge(existing, pointer_block(gov))
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        # A ValueError names its own fix; the others aren't about the ASPEC block.
        fix = {
            UnicodeDecodeError: "Save it as UTF-8, then re-run.",
            ValueError: "Fix that by hand, then re-run.",
        }.get(type(exc), "Make it a file you can read, then re-run.")
        print(f"install.sh: not changing {target}: {exc}.", file=sys.stderr)
        print(f"  {fix}", file=sys.stderr)
        return 1
    if updated == existing:
        print(f"{target}: ASPEC block up to date")
        return 0
    backup = None
    try:
        if existing is not None:
            backup = backup_path(target)
            shutil.copy2(target, backup)
            print(f"CLAUDE.md backup: {backup}")
        # Write through the path (not replace-by-rename): a symlinked CLAUDE.md stays a link.
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(updated)
    except OSError as exc:
        print(f"install.sh: couldn't write {target}: {exc}.", file=sys.stderr)
        if backup is not None and backup.exists():
            print(f"  The file as it was is in {backup}.", file=sys.stderr)
        return 1
    print(f"wrote the ASPEC block to {target}")
    return 0


def skill(src: Path, dst: Path, gov: str, vault: str) -> int:
    # An installed skill dir symlinked into the clone would have the canonical template
    # overwritten with this machine's paths.
    if dst.exists() and os.path.samefile(src, dst):
        print(f"install.sh: skipped {dst}: it is the canonical {src}", file=sys.stderr)
        return 0
    dst.write_text(render(src.read_text(encoding="utf-8"), gov, vault), encoding="utf-8")
    print(f"installed skill: /{dst.parent.name}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 5 and argv[0] == "skill":
        return skill(Path(argv[1]), Path(argv[2]), argv[3], argv[4])
    if len(argv) == 3 and argv[0] == "claude-md":
        return claude_md(Path(argv[1]), argv[2])
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
