"""Docker healthcheck for the worker: healthy if the heartbeat is fresh."""

import sys
import time
from pathlib import Path

HEARTBEAT_FILE = Path("/tmp/worker-heartbeat")  # noqa: S108  # tmpfs inside the container
MAX_AGE_S = 30.0


def main() -> int:
    try:
        age = time.time() - float(HEARTBEAT_FILE.read_text())
    except (OSError, ValueError):
        return 1
    return 0 if age < MAX_AGE_S else 1


if __name__ == "__main__":
    sys.exit(main())
