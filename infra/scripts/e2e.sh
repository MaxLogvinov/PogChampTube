#!/usr/bin/env bash
# Playwright e2e against a deployed stand (docs/plan.md, stage 7).
#   infra/scripts/e2e.sh [https://127.0.0.1]
# Runs in the official Playwright image with host networking, so the browser reaches the
# stand at exactly its PUBLIC_ORIGIN (the API checks Origin on every change).
# The tests create their own accounts and videos (unique handles e2e_/own_/frd_*): run them
# against a test stand, not one with real users.
set -euo pipefail

BASE_URL="${1:-https://127.0.0.1}"
IMAGE="mcr.microsoft.com/playwright:v1.65.1-noble" # must match @playwright/test in e2e/
cd "$(dirname "$0")/../../e2e"

MSYS_NO_PATHCONV=1 docker run --rm --network host --ipc=host \
    -e E2E_BASE_URL="$BASE_URL" -v "$PWD:/e2e" -w /e2e "$IMAGE" \
    sh -c "npm ci --no-audit --no-fund >/dev/null && npx tsc --noEmit && npx playwright test"
