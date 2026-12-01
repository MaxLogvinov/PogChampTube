"""PreToolUse hook for Bash: stop the agent from leaking or committing secrets.

Blocks (exit code 2, reason on stderr -> shown to the agent):
  * reading secret files with a reader command: `cat .env`, `grep X .env.bak`, `< .env` ...
  * force-adding secret files: `git add -f .env`
  * `git commit` while a secret-looking file is staged

Secret files: `.env`, `.env.<anything>` except `.env.example`, `*.pem`, `*.key`.

Only real command arguments are inspected: heredoc bodies, quoted text inside other
commands and output redirections (`cat > notes.md`) are not treated as reads. This keeps
the guard strict on actual reads without false positives on text that merely mentions
".env" (e.g. a comment written into a file).
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys

SECRET_NAME = re.compile(r"(^|/)(\.env(?!\.example$)(\.[\w.-]+)?|[^/]+\.pem|[^/]+\.key)$")
PATH_LIKE = re.compile(r"^[\w./~-]+$")  # filename tokens only, not regex/pattern arguments
READERS = {
    "cat", "type", "head", "tail", "less", "more", "bat", "grep", "egrep", "rg", "awk",
    "sed", "strings", "xxd", "od", "hexdump", "base64", "cp", "mv", "scp", "curl",
    "source", ".", "Get-Content", "gc", "openssl", "python", "python3", "node",
}
WRAPPERS = {"sudo", "env", "nohup", "time", "command", "exec"}
SEPARATORS = re.compile(r"\|\||&&|[|;&\n]")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2\s*(?=\n|$)", re.S)
STAGED_SECRET = re.compile(r"(^|/)(\.env(?!\.example$)(\.[\w-]+)?|.+\.pem|.+\.key)$")


def block(reason: str) -> None:
    print(f"Blocked by guard_secrets hook: {reason}", file=sys.stderr)
    sys.exit(2)


def is_secret(token: str) -> bool:
    return bool(PATH_LIKE.match(token)) and bool(SECRET_NAME.search(token))


def strip_heredocs(command: str) -> str:
    """Drop heredoc bodies: they are data written somewhere, not files being read."""
    return HEREDOC.sub("<<HEREDOC\n", command)


def reads_secret(segment: str) -> bool:
    try:
        tokens = shlex.split(segment, posix=True)
    except ValueError:
        tokens = segment.split()
    while tokens and (tokens[0] in WRAPPERS or "=" in tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return False
    # Input redirection reads a file whatever the command is: `x < .env`.
    for prev, tok in zip(tokens, tokens[1:], strict=False):
        if prev in {"<", "0<"} and is_secret(tok):
            return True
        if tok.startswith("<") and len(tok) > 1 and is_secret(tok.lstrip("<")):
            return True
    if tokens[0].rsplit("/", 1)[-1] not in READERS:
        return False
    args = tokens[1:]
    skip_next = False
    for tok in args:
        if skip_next:  # target of an output redirection is written, not read
            skip_next = False
            continue
        if tok in {">", ">>", "2>", "&>", "1>"}:
            skip_next = True
            continue
        if tok.startswith((">", "2>", "&>")):
            continue
        if is_secret(tok):
            return True
    return False


def force_adds_secret(segment: str) -> bool:
    try:
        tokens = shlex.split(segment, posix=True)
    except ValueError:
        tokens = segment.split()
    if tokens[:2] != ["git", "add"] or not ({"-f", "--force"} & set(tokens)):
        return False
    return any(is_secret(t) for t in tokens[2:])


def check(command: str) -> str | None:
    """Return a block reason, or None if the command is fine."""
    for segment in SEPARATORS.split(strip_heredocs(command)):
        if reads_secret(segment):
            return "reading secret files (.env, *.pem, *.key) is not allowed. Use .env.example."
        if force_adds_secret(segment):
            return "force-adding secret files to git is not allowed."
    return None


def main() -> None:
    try:
        command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    except (json.JSONDecodeError, AttributeError):
        return

    reason = check(command)
    if reason:
        block(reason)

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
