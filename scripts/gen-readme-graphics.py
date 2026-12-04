"""Generate the README graphics (light + dark variants) into docs/assets/.

    .venv/bin/python scripts/gen-readme-graphics.py

Writes hero, gate, lifecycle and layers SVGs. Counts come from the repo as it stands:
standards from index.json (refused if `checks/build-index.py --check` says it is stale),
rules from each standard's `### ID-NN — ` headings (the pattern checks/lint-framework.py
enforces) less any marked [RETIRED], slash commands from skills/*/SKILL.md, invariants from
the Constitution's `## Cn — ` headings. Re-run this after any change to the catalog and
commit the regenerated SVGs.

Still hand-maintained: the gate graphic's fixture output (FAIL (6) / FAIL (5), the row
details, "7 more rows"), which must match run-verification.py on
examples/noncompliant-fixture; the counts in README.md and docs/field-guide.html prose; and
the field-guide PNG previews, which are headless-Chrome screenshots of the Pages site.

Palette mirrors docs/field-guide.html so README, graphics and field guide read as one system.
"""

import json
import re
import subprocess  # nosec B404 - fixed argv, no shell
import sys
from html import escape as html_escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "assets"

# Same pattern as checks/lint-framework.py's RULE_HEADING_RE, keeping the title.
RULE_HEADING_RE = re.compile(r"^### [A-Z]+-[A-Z0-9]+-\d{2} — (.*)$", re.MULTILINE)
INVARIANT_RE = re.compile(r"^## C\d+ — ", re.MULTILINE)
# Fixed by the tier model and the enforcement layers; changing either needs an ADR.
TIERS = 4
LAYERS = 3
WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def catalog_counts():
    """Return the counts the graphics show, read from the repo as it stands."""
    fresh = subprocess.run(  # nosec B603 - fixed argv
        [sys.executable, str(ROOT / "checks" / "build-index.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if fresh.returncode != 0:
        sys.exit("index.json is stale: run checks/build-index.py first\n" + fresh.stdout)
    standards = json.loads((ROOT / "index.json").read_text(encoding="utf-8"))["standards"]
    titles = [
        title
        for s in standards
        for title in RULE_HEADING_RE.findall((ROOT / s["path"]).read_text(encoding="utf-8"))
    ]
    constitution = (ROOT / "constitution" / "CONSTITUTION.md").read_text(encoding="utf-8")
    return {
        "standards": len(standards),
        "rules": sum(1 for title in titles if not title.startswith("[RETIRED]")),
        "commands": sum(1 for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file()),
        "invariants": len(INVARIANT_RE.findall(constitution)),
    }


def escape(s):
    """Escape &, < and > for SVG text; quotes stay as typed."""
    return html_escape(s, quote=False)


def words(n):
    return WORDS[n] if n < len(WORDS) else str(n)


PALETTES = {
    "light": dict(
        paper="#F6F8F7",
        surface="#FFFFFF",
        ink="#1B2320",
        muted="#3E4E47",
        hairline="#C8D1CC",
        accent="#0A5A4A",
        accent_soft="#E3EFEA",
        fail="#8B2E26",
        fail_soft="#F5E6E3",
        code_bg="#EDF2EF",
        ok_soft="#E3EFEA",
    ),
    "dark": dict(
        paper="#141A18",
        surface="#1C2422",
        ink="#E4EAE7",
        muted="#A3B0AA",
        hairline="#2A342F",
        accent="#5CC4A8",
        accent_soft="#1E332C",
        fail="#E08A7E",
        fail_soft="#392420",
        code_bg="#202A26",
        ok_soft="#1E332C",
    ),
}

SERIF = "'Iowan Old Style','Palatino Linotype',Palatino,'Book Antiqua',Georgia,serif"
SANS = "system-ui,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"


def base_css(p):
    return f"""
  .serif{{font-family:{SERIF}}} .sans{{font-family:{SANS}}} .mono{{font-family:{MONO}}}
  .ink{{fill:{p["ink"]}}} .muted{{fill:{p["muted"]}}} .accent{{fill:{p["accent"]}}}
  .fail{{fill:{p["fail"]}}}"""


def svg(w, h, title, desc, body, css):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="t d">\n'
        f'<title id="t">{escape(title)}</title>\n<desc id="d">{escape(desc)}</desc>\n'
        f"<style>{css}\n</style>\n{body}\n</svg>\n"
    )


def t(x, y, s, cls, size, weight=None, anchor=None, extra=""):
    a = f' font-size="{size}"'
    if weight:
        a += f' font-weight="{weight}"'
    if anchor:
        a += f' text-anchor="{anchor}"'
    return f'<text x="{x}" y="{y}" class="{cls}"{a}{extra}>{escape(s)}</text>'


# ---------------------------------------------------------------- 1. hero
def hero(p, c):
    W, H = 1200, 360
    b = [
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{p["paper"]}" '
        f'stroke="{p["hairline"]}"/>'
    ]
    b.append(
        t(56, 74, "GOVERNANCE FOR CLAUDE CODE", "mono accent", 14, extra=' letter-spacing="2.4"')
    )
    b.append(t(52, 156, "ASPEC", "serif ink", 92, 600, extra=' letter-spacing="2"'))
    b.append(t(56, 200, "Agent Safety, Performance, Enforcement & Compliance", "sans muted", 22))
    b.append(
        t(
            56,
            238,
            "Rules your agent follows by default, and a definition of “done”",
            "sans ink",
            19,
        )
    )
    b.append(t(56, 263, "that a script decides, not the model.", "sans ink", 19))
    # stats strip
    b.append(f'<line x1="56" y1="290" x2="{W - 56}" y2="290" stroke="{p["hairline"]}"/>')
    stats = [
        (str(c["standards"]), "standards"),
        (str(c["rules"]), "numbered rules"),
        (str(TIERS), "risk tiers"),
        (str(c["commands"]), "slash commands"),
        (str(LAYERS), "enforcement layers"),
    ]
    x = 56
    for num, label in stats:
        b.append(t(x, 330, num, "serif ink", 28, 600))
        nx = x + 18 * len(num) + 10
        b.append(t(nx, 329, label.upper(), "mono muted", 12, extra=' letter-spacing="1.2"'))
        x = nx + 9 * len(label) + 52
    # mini verify panel (decorative)
    px, py, pw, ph = 800, 52, 344, 212
    b.append(
        f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="6" fill="{p["surface"]}" '
        f'stroke="{p["hairline"]}"/>'
    )
    b.append(f'<rect x="{px}" y="{py}" width="{pw}" height="34" rx="6" fill="{p["code_bg"]}"/>')
    b.append(f'<rect x="{px}" y="{py + 28}" width="{pw}" height="6" fill="{p["code_bg"]}"/>')
    b.append(
        f'<line x1="{px}" y1="{py + 34}" x2="{px + pw}" y2="{py + 34}" stroke="{p["hairline"]}"/>'
    )
    b.append(t(px + 16, py + 22, "/verify-compliance", "mono muted", 13))
    rows = [
        ("PASS", "SEC-SECRETS-01"),
        ("PASS", "TST-RATCHET-01"),
        ("PASS", "STK-PY-03"),
        ("PASS", "STK-PY-04"),
        ("PASS", "DEV-GIT-01"),
    ]
    for i, (st, rid) in enumerate(rows):
        y = py + 66 + i * 28
        b.append(
            f'<rect x="{px + 16}" y="{y - 15}" width="52" height="21" rx="3" '
            f'fill="{p["ok_soft"]}"/>'
        )
        b.append(t(px + 42, y, st, "mono accent", 12, 600, "middle"))
        b.append(t(px + 82, y, rid, "mono ink", 14))
    b.append(t(px + pw - 16, py + ph - 14, "done", "mono accent", 13, 600, "end"))
    css = base_css(p)
    return svg(
        W,
        H,
        "ASPEC: Agent Safety, Performance, Enforcement & Compliance",
        "Governance for Claude Code: rules your agent follows by default, and a "
        f"definition of done that a script decides. {c['standards']} standards, "
        f"{c['rules']} numbered rules, {TIERS} risk tiers, {c['commands']} slash commands, "
        f"{LAYERS} enforcement layers.",
        "\n".join(b),
        css,
    )


# ---------------------------------------------------------------- 2. gate terminal (animated)
def gate(p, c):
    W, H = 960, 452
    b = [
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{p["surface"]}" '
        f'stroke="{p["hairline"]}"/>'
    ]
    # window chrome
    b.append(
        f'<path d="M0.5 40 V10.5 a10 10 0 0 1 10 -10 H{W - 10.5} a10 10 0 0 1 10 10 V40 Z" '
        f'fill="{p["code_bg"]}"/>'
    )
    b.append(f'<line x1="0.5" y1="40" x2="{W - 0.5}" y2="40" stroke="{p["hairline"]}"/>')
    for i in range(3):
        b.append(f'<circle cx="{24 + i * 20}" cy="20" r="6" fill="{p["hairline"]}"/>')
    b.append(
        t(
            W / 2,
            25,
            "run-verification.py on examples/noncompliant-fixture · condensed",
            "mono muted",
            12.5,
            anchor="middle",
        )
    )
    # code pane
    b.append(t(28, 72, "src/badproj/__init__.py", "mono muted", 12.5))
    b.append(f'<rect x="24" y="82" width="{W - 48}" height="34" rx="4" fill="{p["code_bg"]}"/>')
    b.append(
        '<g class="sfail">'
        + t(36, 104, "9", "mono muted", 14)
        + t(
            64,
            104,
            'cur = conn.execute(f"SELECT * FROM users WHERE id = {user_id}")',
            "mono fail",
            14,
        )
        + "</g>"
    )
    b.append(
        '<g class="spass">'
        + t(36, 104, "9", "mono muted", 14)
        + t(
            64,
            104,
            'cur = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))',
            "mono accent",
            14,
        )
        + "</g>"
    )
    # terminal
    y0 = 152
    b.append(
        t(
            28,
            y0,
            "$ .venv/bin/python checks/run-verification.py --project /tmp/badproj",
            "mono muted",
            13.5,
        )
    )
    hdr = "verify-compliance · tier T2 · "
    b.append(t(28, y0 + 30, hdr, "mono ink", 14, 600))
    hx = 28 + len(hdr) * 8.43
    b.append(f'<g class="sfail">{t(hx, y0 + 30, "FAIL (6)", "mono fail", 14, 600)}</g>')
    b.append(f'<g class="spass">{t(hx, y0 + 30, "FAIL (5)", "mono fail", 14, 600)}</g>')

    def row(y, status, rest, cls_state=""):
        color = p["fail"] if status == "FAIL" else p["accent"]
        soft = p["fail_soft"] if status == "FAIL" else p["ok_soft"]
        g = [
            f'<rect x="38" y="{y - 15}" width="58" height="21" rx="3" fill="{soft}"/>',
            t(67, y, status, "mono", 13, 600, "middle", f' fill="{color}"'),
            t(108, y, rest, "mono ink", 13.5),
        ]
        inner = "".join(g)
        return f'<g class="{cls_state}">{inner}</g>' if cls_state else inner

    ry = y0 + 62
    b.append(row(ry, "FAIL", "STK-PY-05 — waiver expired 2026-07-10"))
    b.append(row(ry + 28, "FAIL", "STK-PY-03 — .venv/bin/ruff check ."))
    b.append(row(ry + 56, "FAIL", "STK-PY-04 — bandit -r src -q", "sfail"))
    b.append(row(ry + 56, "PASS", "STK-PY-04 — bandit -r src -q", "spass"))
    b.append(row(ry + 84, "PASS", "STK-PY-02 — pytest -q"))
    b.append(row(ry + 112, "FAIL", "STK-PY-02 — coverage 66.67% is below baseline 90.00%"))
    b.append(t(108, ry + 136, "… 7 more rows and 7 pending attestations", "mono muted", 13))
    # finding / outcome
    fy = ry + 160
    b.append(
        f'<g class="sfail"><rect x="24" y="{fy}" width="{W - 48}" height="62" rx="4" '
        f'fill="{p["fail_soft"]}"/>'
        + t(
            40,
            fy + 25,
            ">> Issue: [B608:hardcoded_sql_expressions] Possible SQL injection",
            "mono fail",
            13.5,
        )
        + t(
            40,
            fy + 47,
            "   CWE: CWE-89 · Location: src/badproj/__init__.py:9:23",
            "mono fail",
            13.5,
        )
        + "</g>"
    )
    b.append(
        f'<g class="spass"><rect x="24" y="{fy}" width="{W - 48}" height="62" rx="4" '
        f'fill="{p["ok_soft"]}"/>'
        + t(40, fy + 25, "Query parameterized: STK-PY-04 now passes.", "mono accent", 13.5)
        + t(40, fy + 47, "The other rows stay red until they're fixed too.", "mono accent", 13.5)
        + "</g>"
    )
    css = (
        base_css(p)
        + """
  .spass{opacity:0}
  @keyframes showfail{0%,44%{opacity:1}50%,94%{opacity:0}100%{opacity:1}}
  @keyframes showpass{0%,44%{opacity:0}50%,94%{opacity:1}100%{opacity:0}}
  .sfail{animation:showfail 12s ease-in-out infinite}
  .spass{animation:showpass 12s ease-in-out infinite}
  @media (prefers-reduced-motion: reduce){"""
        + ".sfail{animation:none;opacity:1}.spass{animation:none;opacity:0}}"
    )
    return svg(
        W,
        H,
        "The verify gate catches an f-string SQL injection",
        "run-verification.py on the noncompliant fixture prints verify-compliance tier T2 "
        "FAIL (6). The STK-PY-04 row fails because bandit reports B608, possible SQL "
        "injection, at src/badproj/__init__.py line 9. After the query is parameterized "
        "the STK-PY-04 row passes and the count drops to FAIL (5); the other rows stay "
        "red until fixed.",
        "\n".join(b),
        css,
    )


# ---------------------------------------------------------------- 3. lifecycle
def lifecycle(p, c):
    W, H = 1164, 500
    cw, gap, x0 = 196, 32, 28
    cols = [x0 + i * (cw + gap) for i in range(5)]
    ry, rh = 122, 116  # main row
    by, bh = 360, 104  # bottom row
    b = [
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{p["paper"]}" '
        f'stroke="{p["hairline"]}"/>'
    ]
    b.append(
        f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
        f'fill="{p["muted"]}"/></marker>'
        f'<marker id="ahf" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
        f'fill="{p["fail"]}"/></marker>'
        f'<marker id="aha" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
        f'fill="{p["accent"]}"/></marker></defs>'
    )
    # constitution band
    b.append(
        f'<rect x="{x0}" y="24" width="{W - 2 * x0}" height="52" rx="5" fill="{p["accent_soft"]}" '
        f'stroke="{p["accent"]}"/>'
    )
    b.append(t(x0 + 20, 56, "Constitution", "serif ink", 19, 600))
    b.append(
        t(
            x0 + 148,
            56,
            f"{words(c['invariants'])} invariants, loaded for every task at every tier: "
            "secrets never "
            "touch git · done means verified · deviations are visible",
            "sans muted",
            14,
        )
    )

    def box(x, y, w, h, title, lines, mono_title=False, accent=False, tag=None):
        fill = p["accent_soft"] if accent else p["surface"]
        stroke = p["accent"] if accent else p["hairline"]
        g = [
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" '
            f'fill="{fill}" stroke="{stroke}"/>'
        ]
        g.append(
            t(
                x + 14,
                y + 28,
                title,
                ("mono accent" if mono_title else "sans ink"),
                15 if mono_title else 16,
                600,
            )
        )
        for i, ln in enumerate(lines):
            g.append(t(x + 14, y + 52 + i * 19, ln, "sans muted", 13.5))
        if tag:
            g.append(
                f'<rect x="{x + w - 14 - len(tag) * 9 - 12}" y="{y + 12}" '
                f'width="{len(tag) * 9 + 12}" '
                f'height="22" rx="3" fill="{p["code_bg"]}"/>'
            )
            g.append(
                t(
                    x + w - 14 - (len(tag) * 9 + 12) / 2,
                    y + 28,
                    tag,
                    "mono accent",
                    13,
                    600,
                    "middle",
                )
            )
        return "".join(g)

    steps = [
        ("A task", ["a feature, a fix,", "a new project"], False, None),
        ("/govern", ["tier rubric (T1–T4)", "+ selector over", "index.json"], True, None),
        (
            "GOVERNANCE.md",
            ["tier · pinned versions", "waivers · approvals", "attestations"],
            True,
            None,
        ),
        (
            "Build",
            ["matched rules in context;", "hooks block secret", "writes and bad commits"],
            False,
            None,
        ),
        (
            "/verify-compliance",
            ["gates run every pinned", "check; advisory rules", "are attested"],
            True,
            None,
        ),
    ]
    for i, (ti, ln, mono, tag) in enumerate(steps):
        b.append(box(cols[i], ry, cw, rh, ti, ln, mono, tag=tag))
    # layer badges on the top edge: H on Build, G + A on verify
    for col, tags in ((3, ["H"]), (4, ["A", "G"])):
        for j, tg in enumerate(tags):
            bx = cols[col] + cw - 14 - 21 - j * 26
            b.append(
                f'<rect x="{bx}" y="{ry - 11}" width="21" height="22" rx="3" fill="{p["code_bg"]}" '
                f'stroke="{p["hairline"]}"/>'
            )
            b.append(t(bx + 10.5, ry + 5, tg, "mono accent", 13, 600, "middle"))
    cy = ry + rh / 2
    for i in range(4):
        b.append(
            f'<line x1="{cols[i] + cw}" y1="{cy}" x2="{cols[i + 1] - 2}" y2="{cy}" '
            f'stroke="{p["muted"]}" stroke-width="1.5" marker-end="url(#ah)"/>'
        )
    # fix loop: verify -> build, below the main row
    lx1, lx2 = cols[4] + 40, cols[3] + cw - 40
    b.append(
        f'<path d="M{lx1} {ry + rh} C{lx1} {ry + rh + 58}, '
        f'{lx2} {ry + rh + 58}, {lx2} {ry + rh + 3}" '
        f'fill="none" stroke="{p["fail"]}" stroke-width="1.5" stroke-dasharray="5 4" '
        f'marker-end="url(#ahf)"/>'
    )
    b.append(t((lx1 + lx2) / 2, ry + rh + 70, "FAIL: fix, re-run", "mono fail", 13, 600, "middle"))
    # PASS -> done
    dx = cols[4] + cw - 30
    b.append(
        f'<line x1="{dx}" y1="{ry + rh}" x2="{dx}" y2="{by - 2}" stroke="{p["accent"]}" '
        f'stroke-width="1.5" marker-end="url(#aha)"/>'
    )
    b.append(t(dx - 8, by - 22, "PASS", "mono accent", 13, 600, "end"))
    # bottom row (right to left): Done, harvest, evolve, standards
    bottom = [
        (cols[4], "Done", ["last_verified stamped", "in GOVERNANCE.md"], False, True),
        (cols[3], "/harvest-learnings", ["friction captured", "as a learning note"], True, False),
        (
            cols[2],
            "/evolve-standards",
            ["approved diffs, with", "version bump + changelog"],
            True,
            False,
        ),
        (cols[1], "standards/", ["versioned rules;", "index.json rebuilt"], True, False),
    ]
    for x, ti, ln, mono, acc in bottom:
        b.append(box(x, by, cw, bh, ti, ln, mono, accent=acc))
    bcy = by + bh / 2
    for i in (4, 3, 2):
        b.append(
            f'<line x1="{cols[i]}" y1="{bcy}" x2="{cols[i - 1] + cw + 2}" y2="{bcy}" '
            f'stroke="{p["muted"]}" stroke-width="1.5" stroke-dasharray="5 4" '
            f'marker-end="url(#ah)"/>'
        )
    # standards -> /govern
    sx = cols[1] + cw / 2
    b.append(
        f'<line x1="{sx}" y1="{by}" x2="{sx}" y2="{ry + rh + 2}" stroke="{p["muted"]}" '
        f'stroke-width="1.5" stroke-dasharray="5 4" marker-end="url(#ah)"/>'
    )
    b.append(t(sx + 10, (by + ry + rh) / 2 + 5, "next task selects from", "sans muted", 13))
    b.append(t(sx + 10, (by + ry + rh) / 2 + 23, "the updated catalog", "sans muted", 13))
    # legend
    lgx, lgy = cols[0], by + 6
    b.append(t(lgx, lgy + 14, "ENFORCEMENT", "mono muted", 11.5, extra=' letter-spacing="1.4"'))
    for i, (k, v) in enumerate(
        [
            ("H", "hook: blocks the action"),
            ("G", "gate: blocks “done”"),
            ("A", "attestation: on record"),
        ]
    ):
        yy = lgy + 40 + i * 24
        b.append(
            f'<rect x="{lgx}" y="{yy - 15}" width="21" height="21" rx="3" fill="{p["code_bg"]}" '
            f'stroke="{p["hairline"]}"/>'
        )
        b.append(t(lgx + 10.5, yy, k, "mono accent", 13, 600, "middle"))
        b.append(t(lgx + 30, yy, v, "sans muted", 13))
    css = base_css(p)
    return svg(
        W,
        H,
        "The ASPEC lifecycle",
        "The Constitution applies to every task. A task goes to /govern, which classifies "
        "the tier and selects standards from index.json, then writes GOVERNANCE.md. During "
        "the build, hooks (H) block secret writes and bad commits. /verify-compliance runs "
        "gates (G) and records attestations (A). On FAIL the agent fixes and re-runs; on "
        "PASS the task is done and last_verified is stamped. Friction goes to "
        "/harvest-learnings, then /evolve-standards turns it into versioned changes in "
        "standards/, which the next /govern selects from.",
        "\n".join(b),
        css,
    )


# ---------------------------------------------------------------- 4. enforcement layers
def layers(p, c):
    W, H = 1000, 250
    gap, x0 = 20, 0
    cw = (W - 2 * gap) / 3
    cards = [
        (
            "H",
            "Hooks",
            "block the action",
            [
                "A Claude Code hook refuses a Write or",
                "Edit that contains a live-secret pattern.",
                "Git hooks refuse secret commits and",
                "failing pushes.",
            ],
            "pre-write-secret-scan.sh",
        ),
        (
            "G",
            "Gates",
            "block “done”",
            [
                "CI jobs and /verify-compliance checks:",
                "lint, tests, coverage ratchet, gitleaks,",
                "SAST, dependency audit. A failing",
                "check means the task isn't finished.",
            ],
            "run-verification.py → exit 1",
        ),
        (
            "A",
            "Attestations",
            "put drift on record",
            [
                "Advisory rules need an explicit yes or",
                "no in GOVERNANCE.md. Saying no is",
                "allowed; saying nothing is not.",
                "",
            ],
            "followed: false  # with a note",
        ),
    ]
    b = []
    for i, (k, name, sub, lines, ex) in enumerate(cards):
        x = x0 + i * (cw + gap) + 0.5
        b.append(
            f'<rect x="{x}" y="0.5" width="{cw - 1}" height="{H - 1}" rx="6" fill="{p["surface"]}" '
            f'stroke="{p["hairline"]}"/>'
        )
        b.append(
            f'<path d="M{x} 6.5 a6 6 0 0 1 6 -6 H{x + cw - 7} a6 6 0 0 1 6 6 V4 H{x} Z" '
            f'fill="{p["accent"]}"/>'
        )
        b.append(f'<rect x="{x}" y="0.5" width="{cw - 1}" height="4" rx="2" fill="{p["accent"]}"/>')
        b.append(
            f'<rect x="{x + 20}" y="24" width="40" height="40" rx="5" fill="{p["accent_soft"]}"/>'
        )
        b.append(t(x + 40, 52, k, "mono accent", 22, 700, "middle"))
        b.append(t(x + 74, 42, name, "sans ink", 18, 650))
        b.append(t(x + 74, 62, sub, "sans accent", 14, 600))
        for j, ln in enumerate(lines):
            if ln:
                b.append(t(x + 20, 98 + j * 21, ln, "sans muted", 14))
        b.append(
            f'<rect x="{x + 20}" y="{H - 50}" width="{cw - 41}" height="30" rx="4" '
            f'fill="{p["code_bg"]}"/>'
        )
        b.append(t(x + 32, H - 30, ex, "mono ink", 13))
    css = base_css(p)
    return svg(
        W,
        H,
        "Three enforcement layers",
        "H, hooks: block the action, such as a file write containing a live secret or a "
        "failing push. G, gates: block done; CI jobs and /verify-compliance checks. "
        "A, attestations: advisory rules need an explicit yes or no in GOVERNANCE.md.",
        "\n".join(b),
        css,
    )


def main():
    counts = catalog_counts()
    OUT.mkdir(parents=True, exist_ok=True)
    graphics = [("hero", hero), ("gate", gate), ("lifecycle", lifecycle), ("layers", layers)]
    for name, fn in graphics:
        for mode, pal in PALETTES.items():
            path = OUT / f"{name}-{mode}.svg"
            path.write_text(fn(pal, counts), encoding="utf-8")
            print(f"{path.relative_to(ROOT)}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
