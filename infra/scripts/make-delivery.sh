#!/usr/bin/env bash
# Build the delivery archive (stage 10): the whole repository with its .git history.
#   infra/scripts/make-delivery.sh [output.zip]
# The archive is made from a fresh clone of the committed history, so nothing that is not in
# git can leak into it: no .env, certificates, node_modules, caches or local test artefacts.
# Fails if the working tree has uncommitted changes or a piece of the AI harness is missing.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$ROOT/../pogchamptube-$(date -u +%Y%m%d).zip}"
cd "$ROOT"

die() { echo "error: $*" >&2; exit 1; }

[ -z "$(git status --porcelain)" ] || die "uncommitted changes; commit them first (git status)"

# The AI harness that is part of the delivery (docs/ai-workflow.md).
for path in CLAUDE.md .mcp.json .claude/settings.json \
    .claude/agents/code-reviewer.md .claude/agents/security-reviewer.md .claude/agents/test-writer.md \
    .claude/commands/stage-review.md .claude/commands/verify-deploy.md \
    .claude/hooks/guard_secrets.py .claude/hooks/format_changed_file.py \
    .claude/skills/db-migration/SKILL.md .claude/skills/new-endpoint/SKILL.md \
    .claude/skills/pentest/SKILL.md docs/ai-workflow.md ai-sessions/README.md; do
    git ls-files --error-unmatch "$path" >/dev/null 2>&1 || die "harness file not committed: $path"
done
ls ai-sessions/*/*.jsonl >/dev/null 2>&1 || die "no session logs in ai-sessions/: run collect-sessions.sh and commit"

# Secrets must never be in the history (belt and braces: .gitignore already excludes them).
if git log --all --name-only --format= | grep -E '(^|/)\.env($|\.)' | grep -vq '\.env\.example$'; then
    die ".env (or a copy) is in the git history"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
git clone --quiet --no-local "$ROOT" "$TMP/pogchamptube"
# Keep every local branch (one per stage, merged with --no-ff), not only the current one.
for branch in $(git for-each-ref --format='%(refname:short)' refs/heads); do
    [ "$branch" = "$(git branch --show-current)" ] ||
        git -C "$TMP/pogchamptube" branch --quiet "$branch" "origin/$branch"
done
git -C "$TMP/pogchamptube" remote remove origin  # no path of this machine in the archive

PY=""
for candidate in python3 python; do  # on Windows `python3` may be a Store stub that fails
    if "$candidate" -c "" >/dev/null 2>&1; then PY="$candidate"; break; fi
done
[ -n "$PY" ] || die "python 3 is required to build the zip"
"$PY" - "$TMP" "$OUT" <<'PY'
import os
import subprocess
import sys
import time
import zipfile

base, out = sys.argv[1], sys.argv[2]
repo = os.path.join(base, "pogchamptube")
# File modes from git (100755 = executable), not from the filesystem: Windows has none.
index = subprocess.run(
    ["git", "-C", repo, "ls-files", "-s"], capture_output=True, text=True, check=True
).stdout
executable = {line.split("\t", 1)[1] for line in index.splitlines() if line.startswith("100755")}
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(repo):
        for name in files:
            path = os.path.join(root, name)
            rel = os.path.relpath(path, repo).replace(os.sep, "/")
            info = zipfile.ZipInfo("pogchamptube/" + rel, time.localtime(os.path.getmtime(path))[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            # Made on Windows, Python marks entries as DOS ones and unzip then ignores the Unix
            # mode: deploy.sh lost its exec bit (found by the clean-VM run). Mark them Unix.
            info.create_system = 3
            info.external_attr = (0o100755 if rel in executable else 0o100644) << 16
            with open(path, "rb") as f:
                z.writestr(info, f.read())
PY
echo "delivery archive: $OUT ($(du -h "$OUT" | cut -f1)), HEAD $(git rev-parse --short HEAD)"
