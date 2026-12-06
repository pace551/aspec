#!/usr/bin/env bash
# install.sh — install ASPEC (Agent Safety, Performance, Enforcement & Compliance).
#
#   checks/install.sh              install/refresh skills into ~/.claude/skills (safe, default)
#   checks/install.sh --vault PATH|none
#                                  set the Obsidian vault (an existing directory) or turn
#                                  learnings capture off; needed on a first run with no input
#   checks/install.sh --global-claude   also put the ASPEC pointer block in
#                                  ~/.claude/CLAUDE.md, between <!-- ASPEC:BEGIN/END -->
#                                  markers; the rest of the file is left as it is, and a
#                                  timestamped backup is made before any change
#   checks/install.sh --hooks      also wire hooks into ~/.claude/settings.json
#                                  (BLOCKING secret-scan hook — run only with explicit
#                                  user consent; makes a timestamped settings backup)
#
# Writes ~/.claude/aspec.json with resolved paths (governance repo, Obsidian vault).
# The vault comes from --vault, else the stored answer (a directory that still exists,
# or `none`), else a prompt read from stdin; with no input to read, it exits 2 and
# names --vault. Skills are templated with these paths at install time so the
# canonical sources in skills/ stay portable.
#
# Idempotent; canonical sources stay in this repo (edit here, re-run to propagate).
set -euo pipefail

GOV="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_DST="$HOME/.claude/skills"
CONFIG="$HOME/.claude/aspec.json"
DO_CLAUDE=false
DO_HOOKS=false
VAULT_FLAG=""
VAULT_FLAG_SET=false
while [ $# -gt 0 ]; do
  case "$1" in
    --global-claude) DO_CLAUDE=true ;;
    --hooks) DO_HOOKS=true ;;
    --vault)
      [ $# -ge 2 ] || { echo "install.sh: --vault needs PATH or none" >&2; exit 2; }
      VAULT_FLAG=$2; VAULT_FLAG_SET=true; shift ;;
    --vault=*) VAULT_FLAG=${1#--vault=}; VAULT_FLAG_SET=true ;;
    *) echo "install.sh: unknown flag $1" >&2; exit 2 ;;
  esac
  shift
done

# --- config: resolve the vault ---
# A usable answer is `none` or an absolute path to a directory that exists.
vault_usable() { [ "$1" = none ] || { [ "${1#/}" != "$1" ] && [ -d "$1" ]; }; }
# The logical path keeps a symlinked vault's readable name, but `..` after a symlink
# resolves differently there than in [ -d ]; use the physical path when they disagree.
absolute_dir() {
  local logical physical
  logical=$(CDPATH="" cd -- "$1" && pwd) || return 1
  physical=$(CDPATH="" cd -P -- "$1" && pwd -P) || return 1
  if [ "$(CDPATH="" cd -P -- "$logical" 2>/dev/null && pwd -P)" = "$physical" ]; then
    printf '%s\n' "$logical"
  else
    printf '%s\n' "$physical"
  fi
}
expand_tilde() {
  # The quoted ~ patterns are on purpose: they match a literal ~ in a typed answer or a
  # --vault=~/x value, which the shell never expanded.
  # shellcheck disable=SC2088
  case "$1" in
    "~") printf '%s\n' "$HOME" ;;
    "~/"*) printf '%s\n' "$HOME/${1#\~/}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}
no_vault() {
  echo "install.sh: $1" >&2
  echo "  Re-run with --vault PATH (an existing directory) or --vault none." >&2
  exit 2
}

VAULT_PATH=""
if [ -f "$CONFIG" ]; then
  VAULT_PATH=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get("obsidian_vault") or "")' \
    "$CONFIG" 2>/dev/null || true)
  # Older versions stored the raw answer, so it may start with ~.
  VAULT_PATH=$(expand_tilde "$VAULT_PATH")
fi

if $VAULT_FLAG_SET; then
  [ -n "$VAULT_FLAG" ] || no_vault "--vault needs PATH or none."
  VAULT_FLAG=$(expand_tilde "$VAULT_FLAG")
  if [ "$VAULT_FLAG" = none ]; then
    VAULT_PATH=none
  elif [ -d "$VAULT_FLAG" ]; then
    VAULT_PATH=$(absolute_dir "$VAULT_FLAG") || no_vault "--vault $VAULT_FLAG: can't enter it."
  else
    no_vault "--vault $VAULT_FLAG: not a directory."
  fi
elif ! vault_usable "$VAULT_PATH"; then
  DEFAULT_VAULT="$HOME/Documents/Obsidian/Personal"
  STALE_WHY=""
  if [ -n "$VAULT_PATH" ]; then
    case "$VAULT_PATH" in
      /*) STALE_WHY="the stored vault $VAULT_PATH no longer exists" ;;
      *) STALE_WHY="the stored vault $VAULT_PATH is not an absolute path" ;;
    esac
    echo "install.sh: $STALE_WHY." >&2
  fi
  echo "ASPEC needs your Obsidian vault path for /harvest-learnings and /evolve-standards."
  echo "  (leave blank to use: $DEFAULT_VAULT)"
  echo "  (enter 'none' if you don't use Obsidian — learnings capture will be skipped)"
  while :; do
    printf "  Vault path: "
    VAULT_INPUT=""
    # EOF with nothing typed: no one to ask (CI, a script, stdin closed). A last line
    # without a newline still counts as an answer.
    if ! read -r VAULT_INPUT && [ -z "$VAULT_INPUT" ]; then
      echo
      if [ -n "$STALE_WHY" ]; then
        no_vault "$STALE_WHY, and there is no input to ask for another."
      fi
      no_vault "no Obsidian vault configured, and no input to ask for one."
    fi
    VAULT_INPUT=$(expand_tilde "${VAULT_INPUT:-$DEFAULT_VAULT}")
    if [ "$VAULT_INPUT" = none ]; then VAULT_PATH=none; break; fi
    if [ -d "$VAULT_INPUT" ] && VAULT_PATH=$(absolute_dir "$VAULT_INPUT"); then break; fi
    echo "  not a directory you can enter: $VAULT_INPUT" >&2
    # Piped answers can't be corrected; only a person at a terminal gets another try.
    [ -t 0 ] || no_vault "vault path $VAULT_INPUT is not a directory you can enter."
  done
fi

mkdir -p "$(dirname "$CONFIG")"
python3 - "$CONFIG" "$GOV" "$VAULT_PATH" <<'PYEOF'
import json, sys
path, gov, vault = sys.argv[1], sys.argv[2], sys.argv[3]
config = {"governance_repo": gov, "obsidian_vault": vault}
with open(path, "w") as f:
    json.dump(config, f, indent=2)
    f.write("\n")
print(f"wrote {path}")
PYEOF

# --- governance venv: the interpreter skills and standards run checks/*.py on ---
# A Python 3.11+ with the pinned runtime group (pyproject.toml), so framework scripts never
# land on whatever python3 is first on PATH (macOS ships an end-of-life 3.9).
VENV_PY="$GOV/.venv/bin/python"
venv_ok() {
  [ -x "$VENV_PY" ] && "$VENV_PY" -c 'import sys, yaml; sys.exit(sys.version_info < (3, 11))' 2>/dev/null
}
# Bring the venv to the pinned runtime group; a no-op (no network) when already satisfied.
sync_runtime() {
  "$VENV_PY" -m pip install -q 'pip>=25.1' && # --group needs pip 25.1+
    (cd "$GOV" && "$VENV_PY" -m pip install -q --group runtime)
}
if venv_ok; then
  # A kept venv is synced too, so it can't drift from the pins (e.g. an older PyYAML).
  # It already works, so a failed sync (offline) warns rather than failing the install.
  if sync_runtime; then
    echo "governance venv: ok, synced to the runtime group ($("$VENV_PY" -V))"
  else
    echo "install.sh: warning: couldn't sync $GOV/.venv to the pinned runtime group;" \
      "keeping the existing venv" >&2
    echo "governance venv: ok, NOT synced ($("$VENV_PY" -V))"
  fi
else
  PY=""
  for candidate in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null &&
       "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      PY=$candidate
      break
    fi
  done
  if [ -z "$PY" ]; then
    echo "install.sh: ASPEC needs Python 3.11+ for $GOV/.venv; none found on PATH." >&2
    echo "  Install one (e.g. brew install python@3.14) and re-run checks/install.sh." >&2
    exit 2
  fi
  "$PY" -m venv "$GOV/.venv"
  sync_runtime
  venv_ok || { echo "install.sh: $GOV/.venv was created but can't import PyYAML" >&2; exit 2; }
  echo "governance venv: created ($("$VENV_PY" -V), runtime group)"
fi

# --- skills (templated with resolved paths) ---
# Rendered by install-files.py with the paths as argv: sed would read |, & or \ in a
# path as its own syntax.
mkdir -p "$SKILLS_DST"
for skill in govern bootstrap-repo verify-compliance harvest-learnings evolve-standards; do
  mkdir -p "$SKILLS_DST/$skill"
  "$VENV_PY" "$GOV/checks/install-files.py" skill \
    "$GOV/skills/$skill/SKILL.md" "$SKILLS_DST/$skill/SKILL.md" "$GOV" "$VAULT_PATH"
done

# --- global CLAUDE.md ---
# Only the pointer block install wrote is ASPEC's: install-files.py replaces it (between
# the markers, or unmarked as older versions wrote it) only while its text is what install
# wrote, appends it otherwise, and backs up first.
# A refusal doesn't stop the install: the remaining steps run, then it exits 1.
CLAUDE_REFUSED=false
if $DO_CLAUDE; then
  "$VENV_PY" "$GOV/checks/install-files.py" claude-md "$HOME/.claude/CLAUDE.md" "$GOV" ||
    CLAUDE_REFUSED=true
fi

# --- hooks ---
if $DO_HOOKS; then
  SETTINGS="$HOME/.claude/settings.json"
  BACKUP=""
  if [ -f "$SETTINGS" ]; then
    BACKUP="$SETTINGS.bak.$(date +%Y%m%d%H%M%S)"
    cp "$SETTINGS" "$BACKUP"
  else
    echo "{}" > "$SETTINGS"
  fi
  python3 - "$SETTINGS" "$GOV" <<'EOF'
import json, sys
path, gov = sys.argv[1], sys.argv[2]
with open(path) as f:
    s = json.load(f)
hooks = s.setdefault("hooks", {})

def ensure(event, matcher, cmd, timeout=10):
    entries = hooks.setdefault(event, [])
    for e in entries:
        for h in e.get("hooks", []):
            if h.get("command") == cmd:
                return
    entry = {"hooks": [{"type": "command", "command": cmd, "timeout": timeout}]}
    if matcher is not None:
        entry["matcher"] = matcher
    entries.append(entry)

ensure("PreToolUse", "Write|Edit", f"bash {gov}/hooks/pre-write-secret-scan.sh")
ensure("SessionStart", None, f"bash {gov}/hooks/session-start-banner.sh")
with open(path, "w") as f:
    json.dump(s, f, indent=2)
    f.write("\n")
print(f"hooks wired into {path}")
EOF
  if [ -n "$BACKUP" ]; then
    echo "settings backup: $BACKUP"
  else
    echo "no existing $SETTINGS — created a new one"
  fi
fi

echo "to run verification commands by hand: export GOVERNANCE_DIR=\"$GOV\""
if $CLAUDE_REFUSED; then
  echo "install.sh: finished, but $HOME/.claude/CLAUDE.md was not updated (see above)" >&2
  exit 1
fi
echo "install.sh: done"
