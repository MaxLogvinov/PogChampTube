"""PreToolUse hook for Bash: stop the agent from leaking or committing secrets.

Blocks (exit code 2, reason on stderr -> shown to the agent):
  * printing secret files: cat/type/head/tail/less/more/grep/... of .env, *.pem, *.key
  * force-adding ignored secret files: `git add -f .env`
  * `git commit` while a secret-looking file is staged

`.env.example` is allowed: it is a template without real values.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

SECRET_FILE = r"(?<![\w.-])(?:\S*/)?(?:\.env(?!\.example)(?:\.[\w-]+)?|\S+\.pem|\S+\.key)(?![\w.-])"
READERS = r"\b(?:cat|type|head|tail|less|more|bat|grep|rg|awk|sed|strings|xxd|base64|Get-Content|gc)\b"

READ_SECRET = re.compile(READERS + r"[^|;&]*" + SECRET_FILE)
FORCE_ADD = re.compile(r"\bgit\s+add\b[^|;&]*\s(?:-f|--force)\b[^|;&]*" + SECRET_FILE)
STAGED_SECRET = re.compile(r"(^|/)(\.env(?!\.example)(\.[\w-]+)?|.+\.pem|.+\.key)$")


def block(reason: str) -> None:
    print(f"Blocked by guard_secrets hook: {reason}", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    try:
        command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    except (json.JSONDecodeError, AttributeError):
        return

    if READ_SECRET.search(command):
        block("reading secret files (.env, *.pem, *.key) is not allowed. Use .env.example.")
    if FORCE_ADD.search(command):
        block("force-adding secret files to git is not allowed.")

    if re.search(r"\bgit\s+commit\b", command):
        staged = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            capture_output=True, text=True, timeout=5, check=False,
        ).stdout.splitlines()
        leaked = [f for f in staged if STAGED_SECRET.search(f)]
        if leaked:
            block(f"secret-looking files are staged: {', '.join(leaked)}. Unstage them.")


if __name__ == "__main__":
    main()
    sys.exit(0)
