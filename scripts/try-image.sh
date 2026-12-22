#!/usr/bin/env bash
# Try the image that compose.yaml names, already built or loaded: a fresh start, a drawn picture, and all of it again
# after the container was made anew. Then remove the test's container and volume. Used by the image and release workflows.
set -euo pipefail
cd "$(dirname "$0")/.."
compose() { docker compose --project-name wandbild-try --file compose.yaml --file scripts/try-image.yaml "$@"; }
finish() {
  status=$?
  if [ "$status" -ne 0 ]; then compose logs || true; fi
  compose down --volumes || true
  exit "$status"
}
trap finish EXIT

compose down --volumes  # what an interrupted test left behind
compose up --detach --pull never
python3 scripts/smoke.py http://127.0.0.1:9100
[ "$(compose exec -T wandbild id -u)" = 1000 ] || { echo "try-image: it does not run as the user 1000"; exit 1; }
if compose exec -T wandbild sh -c 'touch /app/x || echo >> /app/run.py || echo >> /app/wandbild/app.py' 2>/dev/null; then echo "try-image: it can change its own code"; exit 1; fi
[[ "$(compose exec -T wandbild date +%Z)" =~ ^CES?T$ ]] || { echo "try-image: the time zone of compose.yaml has no effect"; exit 1; }
found=$(compose exec -T wandbild find /app /data -name '.git' -o -name 'tests' -o -name '.env*' -o -path '/app/*.db' -o -path '/app/*.token' -o -path '/app/*.key')
[ -z "$found" ] || { echo "try-image: these do not belong into the image: $found"; exit 1; }
compose down
compose up --detach --pull never
python3 scripts/smoke.py http://127.0.0.1:9100 --again
docker image ls ghcr.io/ulef1005/wandbild
