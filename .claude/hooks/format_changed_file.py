"""PostToolUse hook: auto-format the file Claude just edited.

Reads the hook payload (JSON) from stdin, picks `tool_input.file_path`, and runs
the formatter that matches the file type, if that formatter is installed:
  *.py                      -> ruff format + ruff check --fix (from PATH or backend/.venv)
  *.ts/*.tsx/*.css/*.json   -> prettier from frontend/node_modules

Never blocks the agent: any problem is reported on stderr and the hook exits 0.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRETTIER_EXT = {".ts", ".tsx", ".js", ".jsx", ".css", ".json", ".html"}


def find_ruff() -> str | None:
    for candidate in (
        ROOT / "backend" / ".venv" / "Scripts" / "ruff.exe",
        ROOT / "backend" / ".venv" / "bin" / "ruff",
    ):
        if candidate.exists():
            return str(candidate)
    return shutil.which("ruff")


def find_prettier() -> str | None:
    bin_dir = ROOT / "frontend" / "node_modules" / ".bin"
    for name in ("prettier.cmd", "prettier"):
        if (bin_dir / name).exists():
            return str(bin_dir / name)
    return None


def run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=25, check=False)
    if result.returncode not in (0, 1):  # ruff check returns 1 when unfixable issues remain
        print(f"[format hook] {' '.join(cmd)} failed: {result.stderr.strip()}", file=sys.stderr)


def main() -> None:
    try:
        payload = json.load(sys.stdin)
        file_path = Path(payload.get("tool_input", {}).get("file_path", ""))
    except (json.JSONDecodeError, AttributeError):
        return
    if not file_path.is_file():
        return

    suffix = file_path.suffix.lower()
    if suffix == ".py":
        ruff = find_ruff()
        if ruff:
            run([ruff, "check", "--fix", "--quiet", str(file_path)])
            run([ruff, "format", "--quiet", str(file_path)])
    elif suffix in PRETTIER_EXT and "frontend" in file_path.parts:
        prettier = find_prettier()
        if prettier:
            run([prettier, "--write", "--log-level", "warn", str(file_path)])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - a formatter must never break the session
        print(f"[format hook] skipped: {exc}", file=sys.stderr)
    sys.exit(0)
