<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" width="100%"
         alt="ASPEC: Agent Safety, Performance, Enforcement & Compliance">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/pace551/aspec/actions/workflows/framework.yml"><img alt="framework CI" src="https://github.com/pace551/aspec/actions/workflows/framework.yml/badge.svg"></a>
  <a href="https://github.com/pace551/aspec/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/pace551/aspec?color=26516E&label=version"></a>
  <img alt="Built for Claude Code" src="https://img.shields.io/badge/built%20for-Claude%20Code-0A5A4A">
</p>

**Rules your Claude Code agent follows by default, and a definition of "done" that a script
decides, not the model.**

`68 standards · 4 risk tiers · 5 slash commands · runs locally`

> **New here?** The [field guide](https://pace551.github.io/aspec/field-guide.html) is the
> visual tour; [`docs/GUIDE.md`](docs/GUIDE.md) is the hands-on walkthrough.

## Why this exists

Hand an AI agent a multi-day build and you usually get something that runs. Then you look
closer. Are the secrets kept out of git? Do the tests check anything real? Is there a budget
alarm on the AWS account? Is the SQL parameterized, or one f-string away from injection?
Without explicit rules, the answers depend on what the model happened to think about that
session.

ASPEC turns those concerns into numbered rules, scales them to how much the project
matters, and backs each one with a check that has an exit code. Its operating principle:

> **Deterministic scripts verify; the LLM complies.**

## See it catch a bug

`examples/noncompliant-fixture` builds a deliberately broken Python project. One planted flaw
is a SQL query built with an f-string. Run the verifier and bandit, the scanner behind rule
`STK-PY-04`, fails it:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/gate-dark.svg">
  <img src="docs/assets/gate-light.svg" width="100%"
       alt="verify-compliance FAIL (6): STK-PY-04 fails on bandit B608, possible SQL injection. Once the query is parameterized, STK-PY-04 passes and the count drops to FAIL (5).">
</picture>

<details>
<summary>Text version (real output, condensed)</summary>

```text
$ .venv/bin/python checks/run-verification.py --project /tmp/badproj
verify-compliance · tier T2 · FAIL (6)
  [  FAIL]  STK-PY-05 — waiver expired 2026-07-10
  [  FAIL] STK-PY STK-PY-03 — .venv/bin/ruff check .
  [  FAIL] STK-PY STK-PY-04 — sh -c 'if [ -d src ]; then .venv/bin/bandit -r src -q; …
  …

$ .venv/bin/bandit -r src -q      # the finding behind STK-PY-04
>> Issue: [B608:hardcoded_sql_expressions] Possible SQL injection vector through string-based query construction.
   CWE: CWE-89
   Location: src/badproj/__init__.py:9:23
```

</details>

The agent may not report done while a required check fails (Constitution C2), so it
parameterizes the query and re-runs. `STK-PY-04` turns to PASS; the others stay red until
fixed. A scanner caught the mistake, not the model.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/lifecycle-dark.svg">
  <img src="docs/assets/lifecycle-light.svg" width="100%"
       alt="Lifecycle: task, /govern, GOVERNANCE.md, build (hooks), /verify-compliance (gates and attestations), done; failures loop back to the build, and learnings loop back into standards/.">
</picture>

- **Constitution** ([`constitution/CONSTITUTION.md`](constitution/CONSTITUTION.md)): ten
  invariants loaded for every task.
- **Standards** ([`standards/`](standards/)): one Markdown file per topic: RFC-2119
  rules with permanent IDs, per-tier applicability, runnable checks. Frontmatter is the API.
- **`index.json`**: a generated catalog `/govern` filters by tier, stack and keywords.
- **`GOVERNANCE.md`**: one per project, holding its tier, pinned standard versions, waivers,
  approvals and attestations.
- **`run-verification.py`**: behind `/verify-compliance`; runs every pinned standard's checks.
  Its exit code is the verdict.

Context gets only what the task needs: the constitution plus rules from standards matching
its stacks and keywords. A full-stack T4 product's brief measures about
10.5k tokens. Enforcement doesn't depend on what was loaded: `/verify-compliance` runs every
pinned standard, so **you cannot dodge a rule by not loading it.**

## Effort scales with risk

`/govern` picks the tier with a first-match rubric ([`constitution/tiers.md`](constitution/tiers.md))
and asks when it's ambiguous.

| Tier | Definition | Posture |
|---|---|---|
| **T1** Personal | Only you run it; breakage costs minutes | Constitution, secrets and git hygiene are hard rules; the rest is advisory. No CI required. |
| **T2** Research | Outputs inform real decisions | T1 plus a test-first analytical core, data provenance and reproducibility. |
| **T3** Product | Internet-exposed, or used by people other than you | Full security, ops and UX rules; CI, staging, accessibility and performance gates. |
| **T4** Commercial | Money changes hands, third-party PII, or a public launch | T3 plus legal baseline, retention and deletion, tested restores, license audit, MFA, DMARC. |

The tier follows the deployment, not the code: a script that gains a URL becomes T3, and
re-running `/govern` adds its standards.

## What it covers

| Family | Standards | Covers |
|---|---|---|
| **SEC** Security | 9 | Secrets, authn/authz, input validation, SAST, supply chain, web hardening, threat models |
| **TST** Testing | 5 | Test-first policy, fixtures, integration and E2E, a coverage ratchet that never goes down |
| **ARC** Architecture | 7 | API design, errors and resilience, idempotency, config, concurrency, modularity |
| **STK** Stacks | 12 | Python, TypeScript, Go, Rust, Next.js, Vite + React, htmx, SwiftUI, and four datastores |
| **INF** Infrastructure | 5 | Terraform/OpenTofu on AWS, containers, serverless, networking, environments |
| **OPS** Operations | 8 | Observability, alerting, deploys, backups with tested restores, incidents, cost, releases |
| **DEV** Process | 6 | Repo bootstrap, CI baseline, git and PR conventions, code review, dependencies, docs |
| **UX** UI/UX | 7 | Accessibility (WCAG 2.2 AA), responsive design, forms, design system, SEO, email, i18n |
| **DATA** Data governance | 3 | Privacy and PII inventory, forward-only migrations, retention |
| **AI** LLM concerns | 4 | Model selection from live data, evals before changes, prompt-injection defense |
| **LEG** Legal | 2 | Dependency license audit, commercial launch baseline (terms, privacy policy) |

Full list: [`INDEX.md`](INDEX.md).

## Rules with teeth

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/layers-dark.svg">
  <img src="docs/assets/layers-light.svg" width="100%"
       alt="Three enforcement layers. H, hooks: block the action. G, gates: block done. A, attestations: advisory rules need an explicit yes or no on record.">
</picture>

| Layer | Blocks | Example |
|---|---|---|
| **H** Hook | The action itself | `pre-write-secret-scan.sh` refuses a Write or Edit containing a live-secret pattern |
| **G** Gate | "Done" | `ruff`, `pytest`, the coverage ratchet, gitleaks, bandit, `pip-audit` |
| **A** Attestation | Nothing; it's on record | `followed: false` plus a note in `GOVERNANCE.md` |

Disagree with a required rule? Grant a waiver: one rule, one reason, and a mandatory expiry.
An agent may draft one but a human grants it. Once it expires the gate fails again, so
renewing it is a fresh decision.

```yaml
waivers:
  - rule_id: STK-PY-05
    reason: "CVE in a transitive dependency we never call; upgrade blocked on numpy"
    expires: 2027-03-01
    granted: 2026-12-04
    granted_by: user
```

## Quick start

**You need** Claude Code, Python 3.11+ and git. [gitleaks](https://github.com/gitleaks/gitleaks) is
optional; without it the secret scan uses a built-in pattern list.

### Try it without installing

None of this touches `~/.claude`.

```bash
git clone https://github.com/pace551/aspec.git && cd aspec
PY=python3.13       # any Python 3.11+; macOS's built-in python3 is 3.9
$PY -m venv .venv && .venv/bin/pip install pyyaml==6.0.3

# What would govern a public Next.js app? (JSON: pinned rules + context brief)
GOVERNANCE_DIR=$PWD .venv/bin/python checks/select-standards.py --tier T3 \
  --stacks typescript,nextjs,web --brief-text "public guestbook" --mode brief

# Watch the gate fail a broken project, citing rule IDs
fixture_dir=$(mktemp -d)    # fresh dir: setup.sh overwrites files
bash examples/noncompliant-fixture/setup.sh "$fixture_dir" --install
GOVERNANCE_DIR=$PWD .venv/bin/python checks/run-verification.py --project "$fixture_dir"

# Hold the framework to its own schema
.venv/bin/python checks/lint-framework.py
```

### Install

```bash
bash checks/install.sh                  # venv + the five skills
bash checks/install.sh --global-claude  # point Claude Code at the framework
bash checks/install.sh --hooks          # optional: blocking secret hook + session banner
```

`--global-claude` adds a short pointer block to `~/.claude/CLAUDE.md`, between
`<!-- ASPEC:BEGIN -->` and `<!-- ASPEC:END -->` markers. The rest of the file stays as it
is: install updates only that block, backs the file up before any change, and changes
nothing when the block is current. If the text between the markers isn't what install
wrote (you edited it), install refuses and leaves the file alone.

> [!NOTE]
> The first run asks for an Obsidian vault path for `/harvest-learnings`. Obsidian is
> optional: enter `none` to skip learnings capture. Your answer is remembered. With no
> terminal to ask (CI, a script), pass `--vault PATH` or `--vault none`.

Re-run `install.sh` after updates.

### First use

Open Claude Code in a project and run `/govern`: it picks the tier, writes `GOVERNANCE.md`
and briefs the session. At the end, `/verify-compliance` decides whether the work is done.

### What install changes

| Path | What | Flag |
|---|---|---|
| `<clone>/.venv` | Python 3.11+ venv, pinned dependencies | always |
| `~/.claude/skills/` | The five skills, with your paths filled in | always |
| `~/.claude/aspec.json` | Your clone and vault paths | always |
| `~/.claude/CLAUDE.md` | A short pointer to the constitution, between `ASPEC:BEGIN`/`END` markers; the rest of the file is kept, and an existing file is backed up before a change | `--global-claude` |
| `~/.claude/settings.json` | A PreToolUse and a SessionStart hook; backs up an existing file first | `--hooks` |

It never touches your projects. Uninstall:

```bash
rm -rf ~/.claude/skills/{govern,bootstrap-repo,verify-compliance,harvest-learnings,evolve-standards}
rm ~/.claude/aspec.json
# delete from <!-- ASPEC:BEGIN --> to <!-- ASPEC:END --> in ~/.claude/CLAUDE.md
# --hooks: remove the two ASPEC hook entries from ~/.claude/settings.json
rm -rf <clone>                # includes the venv
```

## Daily use

| Moment | Do |
|---|---|
| Starting a chunky task | `/govern` → tier + compliance brief |
| New project | `/bootstrap-repo` → scaffold, CI, hooks |
| Before calling anything done | `/verify-compliance` |
| Something felt wrong or missing | `/harvest-learnings` |
| Quarterly | `/evolve-standards` |

## Is ASPEC for you?

**Good fit if you:**

- give Claude Code multi-day builds;
- ship things other people use, and want security, tests and ops covered every session;
- want a definition of "done" you can check, not trust.

**Probably not if you:**

- don't use Claude Code; the skills and hooks depend on it;
- want a hosted service: ASPEC is files and scripts in a repo;
- need audited regulatory compliance; ASPEC certifies nothing.

## Guarantees and limits

**Enforced by code:**

- With `--hooks`, a Claude Code hook blocks Write and Edit calls that contain a live-secret pattern.
- Git hooks installed by `/bootstrap-repo` scan staged changes for secrets and run lint
  before every commit, then tests and the coverage ratchet before every push.
- `run-verification.py` exits non-zero while any required check fails or any waiver has
  expired. The CI workflows `/bootstrap-repo` installs run the same checks as jobs.

**Not guaranteed:**

- Inside a session, "not done until it passes" is an instruction the agent follows. The exit
  code is deterministic; the agent's obedience is not. ASPEC is not a sandbox.
- Attestations are self-reports.
- The secret hook matches a short list of high-confidence patterns, skips lines that look
  like placeholders, and doesn't see writes made through Bash. Any gate is only as good as
  its scanner.
- The legal standards are checklists, not legal advice.
- Each stack has a worked example in [`examples/`](examples/). Python's has a recorded
  verification and SwiftUI's runs in this repo's CI; the others have none recorded.

**Network:** no telemetry. `install.sh` fetches pinned packages from PyPI, and some checks
go online: dependency audits, the web-header check and the accessibility check.

## The framework governs itself

- `checks/build-index.py` refuses to index a standard whose content changed without a
  version bump.
- Its own CI runs self-lint, tests, a coverage ratchet, bandit, `pip-audit`, PR hygiene
  and a full-history gitleaks scan.
- The noncompliant fixture is a negative test you run by hand; the verifier fails it, citing rule IDs.
- The repo has its own [`GOVERNANCE.md`](GOVERNANCE.md), with every `followed: false`
  attestation in the open.

## Documentation

- **Start here:** the [field guide](https://pace551.github.io/aspec/field-guide.html) and
  [`docs/GUIDE.md`](docs/GUIDE.md).
  [![Field guide preview](docs/assets/field-guide-light.png#gh-light-mode-only)](https://pace551.github.io/aspec/field-guide.html)
  [![Field guide preview](docs/assets/field-guide-dark.png#gh-dark-mode-only)](https://pace551.github.io/aspec/field-guide.html)
- **Reference:** [`constitution/CONSTITUTION.md`](constitution/CONSTITUTION.md),
  [`constitution/tiers.md`](constitution/tiers.md), [`INDEX.md`](INDEX.md),
  [`examples/`](examples/).
- **Design and history:** decision records in [`decisions/`](decisions/), and [`CHANGELOG.md`](CHANGELOG.md).

## Contributing

```bash
python3.14 -m venv .venv && .venv/bin/pip install --group dev   # pinned toolchain
.venv/bin/python checks/build-index.py      # regenerate index.json + INDEX.md
.venv/bin/python checks/lint-framework.py   # full self-lint
scripts/lint.sh && scripts/test.sh          # the gates CI runs
```

Editing a standard needs a version bump and a changelog line (`build-index.py` refuses
otherwise); framework-shape changes need an ADR in `decisions/` first. Full rules:
[`CLAUDE.md`](CLAUDE.md).

## License

[Business Source License 1.1](LICENSE). You may use ASPEC to govern your own projects,
commercial ones included, and the code you build with it is yours. You may not offer ASPEC
itself, or a derivative, as a product or service. Each release
becomes MIT three years after it ships; the current Change Date is in `LICENSE`.
