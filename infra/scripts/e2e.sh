#!/usr/bin/env bash
# Playwright e2e against a deployed stand (docs/plan.md, stage 7).
#   infra/scripts/e2e.sh [https://127.0.0.1]
# Runs in the official Playwright image with host networking, so the browser reaches the
# stand at exactly its PUBLIC_ORIGIN (the API checks Origin on every change).
# The tests create their own accounts and videos (unique handles e2e_/own_/frd_*): run them
# against a test stand, not one with real users. A non-local stand needs E2E_ALLOW_REMOTE=1.
# Docker Desktop (Windows/macOS): enable host networking in Settings -> Resources -> Network.
# One run registers 3 accounts; repeated runs within a minute hit the nginx login/register
# rate limit (5/min, burst 10) by design and fail with «Слишком много попыток».
set -euo pipefail

BASE_URL="${1:-https://127.0.0.1}"
case "$BASE_URL" in
https://127.0.0.1 | https://127.0.0.1/ | https://localhost | https://localhost/) ;;
*)
    [ "${E2E_ALLOW_REMOTE:-0}" = 1 ] ||
        { echo "refusing to create test accounts on $BASE_URL (set E2E_ALLOW_REMOTE=1)" >&2; exit 2; }
    ;;
esac
# v1.65.1-noble, pinned by digest; must match @playwright/test in e2e/package.json.
IMAGE="mcr.microsoft.com/playwright@sha256:1507cbfc550a63a6b7396791ca4f00df17beb56342d2447b3f106c306f525579"
cd "$(dirname "$0")/../../e2e"

MSYS_NO_PATHCONV=1 docker run --rm --network host --ipc=host \
    -e E2E_BASE_URL="$BASE_URL" -v "$PWD:/e2e" -w /e2e "$IMAGE" \
    sh -c "npm ci --no-audit --no-fund >/dev/null && npx tsc --noEmit && npx playwright test"
