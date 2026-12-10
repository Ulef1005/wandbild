#!/usr/bin/env bash
# GATE TABLE: the app's gate (group: github-private by default; ai-wiki Test Standard § Gates, Repo Gates).
# A change to this table or to this file needs Ulf's yes: the commit carries `Gate-Approved: <date> "<his words>"`.
# Tiers: commit = .githooks (docs trailer); land = this script on the Mac; ci = this script in check.yml (CI set).
#
# id            tier       trigger                                                    catches
# pytest        ci; land   land: only when origin is not GitHub, or APP_LOCAL_TESTS=1  the test suite
# precache      land, ci   always                                                     the service worker's precache list
# tokens        land, ci   always                                                     design-token provenance
# site          land, ci   always                                                     the docs site builds
# docs-theme    land, ci   always                                                     the docs theme matches the tokens
# docs          land, ci   always                                                     docs trailer report, page checks, Vale
# secrets       land       always (CI: the workflow's gitleaks action, with marker)   secrets in the history and the working copy;
#                                                                                   off GitHub it fails without gitleaks
# An app with rendered checks runs them on the Mac when a screen path changed (athlete-app ADR 0022, engram ADR 0050).
#
# Every step runs, so one failure cannot hide another; the failed steps are listed at the end (App Standard,
# Repo & checks, 2026-10-23). The pytest step runs under the machine lock ~/.cache/gate.lock outside CI (Repo Gates phase 1).
set -uo pipefail
# Repo Gates phase 1 (ai-wiki wiki/projects/repo-gates.md): one test or browser run at a time on this machine.
# heavy <program...> runs a program (not a shell function) under the machine lock ~/.cache/gate.lock, outside CI and
# only where /usr/bin/lockf exists (macOS); a nested gate (GATE_LOCK_HELD set by the outer one) does not lock again.
# Waiting is announced, and a step that waits longer than GATE_WAIT seconds (default 1800) fails instead of hanging.
heavy() {
  if [[ -n ${CI:-} || -n ${GATE_LOCK_HELD:-} || ! -x /usr/bin/lockf ]]; then "$@"; return; fi
  local lock="$HOME/.cache/gate.lock" wait="${GATE_WAIT:-1800}" rc=0
  mkdir -p "$HOME/.cache" || return
  /usr/bin/lockf -k -t 0 "$lock" true 2>/dev/null || rc=$?
  if (( rc == 75 )); then
    echo "gate: waiting up to ${wait}s for the machine lock ($lock: another gate is running tests; holder: lsof $lock)" >&2
  fi
  rc=0
  GATE_LOCK_HELD=1 /usr/bin/lockf -k -t "$wait" "$lock" "$@" || rc=$?
  if (( rc == 75 )); then echo "gate: gave up after ${wait}s waiting for the machine lock $lock" >&2; fi
  return "$rc"
}
cd "$(dirname "$0")/.."
if [[ -n ${APP_VENV:-} && -x "$APP_VENV/bin/python" ]]; then
  PYTHON="$APP_VENV/bin/python"
elif [[ -x .venv/bin/python ]]; then
  PYTHON=.venv/bin/python
elif common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null) \
    && [[ -x "$(dirname "$common")/.venv/bin/python" ]]; then
  # a session or task worktree has no .venv of its own: use the canonical checkout's (2026-10-28)
  PYTHON="$(dirname "$common")/.venv/bin/python"
else
  PYTHON=python3
fi
printf 'Interpreter: %s\n' "$PYTHON"
failed=()
step() {
  local name=$1
  shift
  "$@" || failed+=("$name")
}

tokens() {
  "$PYTHON" scripts/tokens_base.py check
}

docs() {
  # The docs check in report mode over the commits not yet landed (CI passes the pushed range);
  # the blocking check is the commit hook in .githooks/ (App Standard, Repo & checks).
  local range=${DOCS_RANGE:-}
  if [[ -z $range ]] && git rev-parse --verify --quiet '@{upstream}' >/dev/null; then
    range='@{upstream}..HEAD'
  fi
  if [[ -n $range ]]; then
    python3 scripts/check_docs.py range "$range"
  else
    echo 'NOTE: no upstream and no DOCS_RANGE; docs check skipped'
  fi
  # The page checks and Vale are a gate (App Docs Standard: User Docs and Developer Docs); the stale-page report is a report. Vale needs its
  # pinned binary (scripts/vale.py downloads it into the cache); with no network and no cached binary it is skipped with a note rather than failing
  # the gate; in CI (CI is set) an unrun Vale fails the gate.
  local rc=0
  python3 scripts/check_docs.py pages --gate || rc=1
  python3 scripts/check_docs.py stale
  if vale=$(python3 scripts/vale.py path 2>/dev/null); then
    VALE=$vale python3 scripts/vale.py check --gate || rc=1
  elif [[ -n ${CI:-} ]]; then
    echo 'FAILED: no Vale binary in CI (download or checksum failed): the prose gate did not run' >&2
    rc=1
  else
    echo 'NOTE: no Vale binary (no network and nothing cached); prose check skipped'
  fi
  return $rc
}

secrets() {
  if [[ -n ${GITHUB_ACTIONS:-} ]]; then
    # the step after the gitleaks action sets the marker only when the scan step succeeded
    if [[ ${GATE_SECRET_SCAN:-} == "done" ]]; then
      echo "Secret scan: the workflow's gitleaks action is this run's one scan (Repo Gates)."
      return 0
    fi
    echo "ERROR: on GitHub the secret scan is the workflow's gitleaks step, and it did not run or did not pass (no GATE_SECRET_SCAN marker)"
    return 1
  fi
  if ! command -v gitleaks >/dev/null 2>&1; then
    echo 'FAILED: gitleaks is not installed, so the secret scan cannot run; install it (https://github.com/gitleaks/gitleaks#installing).'
    return 1
  fi
  local rc=0 base tree f repo=$PWD
  gitleaks detect --no-banner || rc=1
  # History alone misses what is not committed yet: scan the working copy of every tracked and untracked,
  # not ignored file too. Both scans always run; a copy that fails fails the step, so a partial tree never passes.
  base=$(mktemp -d) || return 1
  tree=$base/tree
  mkdir "$tree" || { rm -rf "$base"; return 1; }
  if git ls-files -z --cached --others --exclude-standard > "$base/list"; then
    while IFS= read -r -d '' f; do
      if [[ -f $f ]]; then
        mkdir -p "$tree/$(dirname "$f")" && cp -p "$f" "$tree/$f" || { echo "ERROR: cannot copy $f for the secret scan"; rc=1; }
      fi
    done < "$base/list"
    # Scanned from inside the copy, so fingerprints are repo-relative (path:rule:line) and .gitleaksignore matches.
    (cd "$tree" && gitleaks dir --no-banner --gitleaks-ignore-path "$repo/.gitleaksignore" .) || rc=1
  else
    echo 'ERROR: git ls-files failed; working-copy secret scan not run'
    rc=1
  fi
  rm -rf "$base"
  return $rc
}

# Repo Gates: a repo whose origin is GitHub leaves the tests to the pull request's check; a Gitolite-only repo (this
# template itself) runs them here. APP_LOCAL_TESTS=1 runs them here anyway (when GitHub cannot).
run_tests=1
if [[ -z ${CI:-} && ${APP_LOCAL_TESTS:-} != 1 ]] && git remote get-url origin 2>/dev/null | grep -Eq '^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)'; then
  run_tests=0
  echo 'Tests: not run here; the pull request'"'"'s check runs them on GitHub (APP_LOCAL_TESTS=1 runs them here)'
fi
(( run_tests )) && step pytest heavy "$PYTHON" -m pytest
step precache "$PYTHON" scripts/check_precache.py
step tokens tokens
step site "$PYTHON" scripts/build_site.py _site
step docs-theme "$PYTHON" scripts/docs_theme.py check
step docs docs
step secrets secrets

if ((${#failed[@]})); then
  printf 'FAILED: %s\n' "${failed[*]}"
  exit 1
fi
if (( run_tests )); then echo 'All checks passed'; else echo 'All checks passed (tests not run here: the pull request'"'"'s check runs them)'; fi
