#!/usr/bin/env bash
# secret-scan.sh — repo/staged secret scan. Backs SEC-SECRETS (layer H at commit time,
# layer G in CI). Uses gitleaks when installed; otherwise falls back to a built-in
# high-signal pattern scan so the gate never silently disappears.
#
# Usage:
#   secret-scan.sh            scan the working-tree content of tracked files (staged
#                             ones included), committed or not; with gitleaks, the git
#                             history as well. gitleaks scans a copy of those files, so
#                             $TMPDIR needs room for them. A working-tree finding is
#                             waived only by a path:rule:line .gitleaksignore entry,
#                             which waives that line for good, history included; one with
#                             a commit (sha:path:rule:line) waives that commit only.
#   secret-scan.sh --staged   scan staged changes only (pre-commit)
# Exit 0 clean, 1 findings, 2 usage/environment error or an incomplete scan.
set -euo pipefail

MODE="tree"
[[ "${1:-}" == "--staged" ]] && MODE="staged"

# LC_ALL=C for every grep below: their error text is matched, and no locale's encoding
# rules may turn a text line into a "binary file matches" message (or drop it).
export LC_ALL=C

HAVE_GITLEAKS=""
command -v gitleaks >/dev/null 2>&1 && HAVE_GITLEAKS=1

if [[ "$MODE" == "staged" && -n "$HAVE_GITLEAKS" ]]; then
  gitleaks protect --staged --no-banner --redact
  exit $?
fi
[[ -z "$HAVE_GITLEAKS" ]] && echo "secret-scan: gitleaks not found — using built-in pattern fallback (brew install gitleaks for full coverage)" >&2

PATTERNS=(
  'AKIA[0-9A-Z]{16}'                          # AWS access key id
  '-----BEGIN (RSA|EC|OPENSSH|DSA|PGP) ?PRIVATE KEY-----'
  'ghp_[A-Za-z0-9]{36}'                       # GitHub PAT
  'github_pat_[A-Za-z0-9_]{22,}'
  'xox[baprs]-[A-Za-z0-9-]{10,}'              # Slack
  'sk-ant-[A-Za-z0-9_-]{20,}'                 # Anthropic
  'sk-proj-[A-Za-z0-9_-]{20,}'                # OpenAI
  'AIza[0-9A-Za-z_-]{35}'                     # Google API key
  '(api[_-]?key|secret|token|passwd|password)["'"'"']?\s*[:=]\s*["'"'"'][A-Za-z0-9_/+=-]{16,}["'"'"']'
)
REGEX=$(IFS='|'; echo "${PATTERNS[*]}")

# Obvious fakes (docs, fixtures) are not findings — same policy as the pre-write hook.
FAKE_FILTER='EXAMPLE|PLACEHOLDER'

if [[ "$MODE" == "staged" ]]; then
  SOURCE=$(git diff --staged --unified=0 | grep -E '^\+' | grep -vE '^\+\+\+' \
    | grep -viE "$FAKE_FILTER" || true)
  if echo "$SOURCE" | grep -qE "$REGEX"; then
    echo "secret-scan: potential secret in staged changes:" >&2
    echo "$SOURCE" | grep -E "$REGEX" | sed 's/\(.\{120\}\).*/\1…/' >&2
    exit 1
  fi
  echo "secret-scan: staged changes clean (fallback scan)"
  exit 0
fi

# ---- Tree mode ----
WORK=$(mktemp -d "${TMPDIR:-/tmp}/secret-scan.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

incomplete() {  # <what> <error file>
  echo "secret-scan: $1 — scan incomplete:" >&2
  cat "$2" >&2
  exit 2
}

# The files to scan: tracked ones, staged included. Their working-tree content is read, so
# a key that is staged or edited but not yet committed is found: `gitleaks detect` alone
# reads commits only, and passed such a key. Outside a git repo nothing is tracked, so
# nothing is scanned; any other git failure (CI's "dubious ownership" refusal, a corrupt
# index) would leave the list empty and the tree "clean", so it fails the scan.
if ! git ls-files -z >"$WORK/files" 2>"$WORK/git.err"; then
  grep -q 'not a git repository' "$WORK/git.err" \
    || incomplete "git could not list the tracked files" "$WORK/git.err"
  cat "$WORK/git.err" >&2
fi
# a ./ prefix, so no path (`-e`, `-C`) is read as a grep option or a tar directive
while IFS= read -r -d '' f; do printf './%s\0' "$f"; done <"$WORK/files" >"$WORK/paths"

# A file the scanner couldn't read fails the scan, except a tracked file deleted from the
# work tree (ENOENT). Errors are captured rather than piped to `grep -q`, whose early exit
# would SIGPIPE the producer and (with pipefail) make a long error list look like none.
check_read_errors() {  # <error file>
  grep -vE ': No such file or directory$|^tar: (Error exit delayed|Exiting with failure status) ' \
    "$1" >"$1.bad" || true
  [[ -s "$1.bad" ]] && incomplete "could not read every file" "$1.bad"
  return 0
}

run_gitleaks() {  # exit 1 on findings, 2 when gitleaks itself fails (a bad config)
  local rc=0
  gitleaks "$@" --no-banner --redact --exit-code 3 || rc=$?
  case $rc in 0) return 0 ;; 3) return 1 ;; *) return 2 ;; esac
}

if [[ -n "$HAVE_GITLEAKS" ]]; then
  # gitleaks can't take a file list and doesn't honor .gitignore (it would flag a local
  # .env), so the listed files are copied, paths kept, and that copy is scanned. Symlinks
  # are copied as links and not followed; a gitlink or nested repo is an empty directory.
  # GNU tar would unquote a name like `a\tb` read by -T (and then miss it as ENOENT); -m
  # keeps a future mtime from turning into an extraction warning.
  TAR_LIST=(--no-recursion --null)
  case "$(tar --version 2>/dev/null || true)" in *"GNU tar"*) TAR_LIST+=(--no-unquote) ;; esac
  mkdir "$WORK/tree"
  tar -cf - "${TAR_LIST[@]}" -T "$WORK/paths" 2>"$WORK/tar.err" \
    | tar -xmf - -C "$WORK/tree" 2>"$WORK/untar.err" || true
  check_read_errors "$WORK/tar.err"
  [[ -s "$WORK/untar.err" ]] && incomplete "could not copy the work tree" "$WORK/untar.err"

  # The copy scan uses the history scan's config and ignore list, tracked or not. The
  # config goes in by absolute path: a relative GITLEAKS_CONFIG, or a symlinked
  # .gitleaks.toml, may not resolve from the copy. An `[extend] path` resolves from the
  # copy, so the file it names must be tracked; if not, gitleaks fails and so does the
  # scan (exit 2), never silently.
  CONFIG=()
  if [[ -n "${GITLEAKS_CONFIG:-}" ]]; then
    case $GITLEAKS_CONFIG in /*) ;; *) CONFIG=(--config "$PWD/$GITLEAKS_CONFIG") ;; esac
  elif [[ -z "${GITLEAKS_CONFIG_TOML:-}" && -e .gitleaks.toml ]]; then
    CONFIG=(--config "$PWD/.gitleaks.toml")
  fi
  # Waivers: the copy scan's findings are path:rule:line, so only an entry of that form
  # waives one. An entry with its commit (sha:path:rule:line, as `gitleaks detect`
  # prints) waives that commit's finding in the history scan only.
  IGNORE=()
  if [[ -e .gitleaksignore ]]; then
    cp .gitleaksignore "$WORK/gitleaksignore" 2>"$WORK/ignore.err" \
      || incomplete "could not read .gitleaksignore" "$WORK/ignore.err"
    IGNORE=(--gitleaks-ignore-path "$WORK/gitleaksignore")
  fi

  status=0
  echo "secret-scan: git history (gitleaks)" >&2
  run_gitleaks detect || status=$?
  # run from the copy, so findings carry repo-relative paths, as ignore entries do
  echo "secret-scan: working tree (gitleaks)" >&2
  rc=0
  (cd "$WORK/tree" && run_gitleaks detect --no-git --source . \
    ${CONFIG[@]+"${CONFIG[@]}"} ${IGNORE[@]+"${IGNORE[@]}"}) || rc=$?
  ((rc > status)) && status=$rc
  if ((rc == 1)) && grep -qE '^[[:space:]]*[0-9a-f]{40}' "$WORK/gitleaksignore" 2>/dev/null; then
    echo "secret-scan: if a finding above was waived by a commit-scoped .gitleaksignore" \
      "entry (sha:path:rule:line): that waives history only. Only path:rule:line waives" \
      "it in the working tree, and does so for good, for any key on that line" >&2
  fi
  exit "$status"
fi

# ---- Fallback pattern scan (install gitleaks for full coverage: brew install gitleaks) ----
# grep's errors used to go to /dev/null, so a file it couldn't read passed unscanned.
SOURCE=$(xargs -0 grep -d skip -InE "$REGEX" --exclude='*.example' \
  --exclude='secret-scan.sh' <"$WORK/paths" 2>"$WORK/grep.err" \
  | grep -viE "$FAKE_FILTER" || true)
check_read_errors "$WORK/grep.err"
if [[ -n "$SOURCE" ]]; then
  echo "secret-scan: potential secrets found:" >&2
  echo "$SOURCE" | sed 's/\(.\{120\}\).*/\1…/' >&2
  exit 1
fi
echo "secret-scan: clean (fallback scan)"
exit 0
