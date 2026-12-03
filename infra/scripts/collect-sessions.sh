#!/usr/bin/env bash
# Copy the Claude Code session logs of this project into ai-sessions/ as they are (stage 10).
#   infra/scripts/collect-sessions.sh
# Run it as the very last step, so the sessions are complete. Copies, never edits:
# - every session started from the project root (…/c--Users-maxlo-dev-PogChampTube/),
#   with its subagents/ transcripts and tool-results/;
# - from the parent folder (…/c--Users-maxlo-dev/), only sessions that mention PogChampTube:
#   that folder is shared by every project under ~/dev.
# The auto-memory folders are not copied.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CLAUDE_PROJECTS="${CLAUDE_PROJECTS:-$HOME/.claude/projects}"
PROJECT_DIR="c--Users-maxlo-dev-PogChampTube"
PARENT_DIR="c--Users-maxlo-dev"
DEST="$ROOT/ai-sessions"

copy_session() { # <source dir> <session id> <dest dir>
    mkdir -p "$3"
    cp -p "$1/$2.jsonl" "$3/"
    if [ -d "$1/$2" ]; then
        cp -rp "$1/$2" "$3/"
    fi
}

n=0
src="$CLAUDE_PROJECTS/$PROJECT_DIR"
for f in "$src"/*.jsonl; do
    [ -e "$f" ] || continue
    copy_session "$src" "$(basename "$f" .jsonl)" "$DEST/$PROJECT_DIR"
    n=$((n + 1))
done

src="$CLAUDE_PROJECTS/$PARENT_DIR"
for f in "$src"/*.jsonl; do
    [ -e "$f" ] || continue
    if grep -qi "pogchamptube" "$f"; then
        copy_session "$src" "$(basename "$f" .jsonl)" "$DEST/$PARENT_DIR"
        n=$((n + 1))
    fi
done

echo "copied $n sessions into ai-sessions/ ($(du -sh "$DEST" | cut -f1)); commit them before make-delivery.sh"
