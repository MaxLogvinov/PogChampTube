"""Self-check for guard_secrets.py: `python .claude/hooks/test_guard_secrets.py`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from guard_secrets import check  # noqa: E402

BLOCKED = [
    "cat .env",
    "cat ./.env",
    "head -5 .env.bak",
    "grep SECRET .env",
    "sudo cat /srv/app/.env",
    "tail -f infra/nginx/certs/server.key",
    "python script.py < .env",
    "source .env && echo ok",
    "cp .env /tmp/x",
    "ls && cat .env.local",
    "base64 server.pem",
    "git add -f .env",
    "git add --force infra/nginx/certs/server.key",
]
ALLOWED = [
    "cat .env.example",
    "cat > env.example <<'EOF'\n# Never commit the real .env\nEOF",
    "cat > notes.md <<EOF\ncat .env\nEOF\necho done",
    "grep -rn MinIO docs/",
    'git status --short -uall | grep -iE "env|cert|\\.key|\\.pem"',
    "git check-ignore -q .env",
    "echo 'see .env for secrets'",
    "docker compose up -d",
    "ls -la .env",
    "git add .env.example",
]

failed = 0
for cmd in BLOCKED:
    if check(cmd) is None:
        print(f"NOT BLOCKED: {cmd!r}")
        failed += 1
for cmd in ALLOWED:
    if check(cmd) is not None:
        print(f"FALSE POSITIVE: {cmd!r}")
        failed += 1
print("ok" if not failed else f"{failed} case(s) failed")
sys.exit(1 if failed else 0)
