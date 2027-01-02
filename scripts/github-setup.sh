#!/usr/bin/env bash
# One-time GitHub set-up for an app repo: what "Use this template" and a plain push do not give you.
#
#   scripts/github-setup.sh --repo OWNER/REPO [--dry-run]
#
# Idempotent; run it again after a change to .github/labels.json. It uses the caller's `gh` login
# (the maintainer's), never a token of its own, and holds no secrets.
#
#   1. Labels from .github/labels.json (created or updated in place; nothing is deleted).
#   2. Issues enabled; "Automatically delete head branches" on (App Standard, since 2026-11-19); Dependabot alerts and automated security fixes switched on. These are the
#      settings GitHub allows on a private repo of the current plan.
#   3. (retired 2026-11-04) No roadmap labels or Project: the plan is the order of the milestones
#      (no now/next/later labels since 2026-11-18); value: and effort: in step 1 stay as scoring.
#   4. An optional bot GitHub App: a check through a gh-bot.py script when GH_BOT names one
#      (GH_BOT=/path/to/gh-bot.py); skipped otherwise.
#   5. A printed list of the settings that need the public flip (secret scanning with push
#      protection, private vulnerability reporting, branch protection), which the API refuses
#      on a private repo. The maintainer switches them on himself after the flip (App Standard, OSS release § 5).
set -euo pipefail

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

REPO=""; DRY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="${2:-}"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) usage ;;
    *) echo "unknown argument: $1" >&2; usage 2 ;;
  esac
done
[[ "$REPO" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || { echo "--repo OWNER/REPO is required" >&2; usage 2; }
command -v gh >/dev/null || { echo "gh is not installed" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 is not installed" >&2; exit 2; }

cd "$(dirname "$0")/.."
LABELS=.github/labels.json
[[ -f "$LABELS" ]] || { echo "missing $LABELS" >&2; exit 2; }
OWNER="${REPO%%/*}"

run() {
  if [[ $DRY -eq 1 ]]; then printf 'dry-run: %q ' "$@"; echo; else "$@"; fi
}

echo "== 1. labels from $LABELS"
label_rows="$(python3 - "$LABELS" <<'PY'
import json, sys
for row in json.load(open(sys.argv[1])):
    for key in ("name", "color", "description"):
        value = row[key]
        if not isinstance(value, str) or "\t" in value or "\n" in value:
            raise SystemExit(f"labels.json: bad {key} in {row}")
    print(row["name"], row["color"], row["description"], sep="\t")
PY
)"
label_failed=0
while IFS=$'\t' read -r name color description; do
  if [[ -z "$name" ]]; then
    echo "   failed to create label: empty name" >&2
    label_failed=1
    continue
  fi
  if run gh label create "$name" --repo "$REPO" --color "$color" --description "$description" --force >/dev/null; then
    echo "   $name"
  else
    echo "   failed to create label: $name" >&2
    label_failed=1
  fi
done <<< "$label_rows"

echo "== 2. issues on; head branches deleted on merge; Dependabot alerts and automated security fixes on"
run gh repo edit "$REPO" --enable-issues --delete-branch-on-merge >/dev/null
run gh api --method PUT "repos/$REPO/vulnerability-alerts" >/dev/null
run gh api --method PUT "repos/$REPO/automated-security-fixes" >/dev/null

echo "== 3. roadmap: the order of the milestones (no bucket labels since 2026-11-18, no Project since 2026-11-04)"

echo "== 4. the agents' GitHub App"
GH_BOT="${GH_BOT:-}"
if [[ -n "$GH_BOT" && -f "$GH_BOT" ]]; then
  if [[ $DRY -eq 1 ]]; then
    echo "   dry-run: python3 $GH_BOT --repo $REPO --check"
  elif python3 "$GH_BOT" --repo "$REPO" --check; then
    echo "   bot reaches $REPO"
  else
    echo "   bot check failed: install the app on $REPO (Settings → GitHub Apps) and register it with the bot"
  fi
else
  if [[ -n "$GH_BOT" ]]; then echo "   GH_BOT=$GH_BOT is not a file: skipped"; else echo "   no GH_BOT set: skipped"; fi
fi

cat <<EOF
== 5. after the maintainer flips the repo public (the API refuses these on a private repo of the current plan):
   - Settings → Code security: secret scanning with push protection; private vulnerability reporting;
     CodeQL default setup
   - Settings → Branches: protect main against force-push and deletion (no required reviews while one
     maintainer pushes straight)
   - Settings → Pages: source "GitHub Actions" once pages.yml is in place (docs/workflows/README.md)
EOF

[[ $label_failed -eq 0 ]] || exit 1
