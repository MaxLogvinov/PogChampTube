"""Worker process entry point: `python -m app.worker`.

Stage 2: no job handlers yet. The loop only checks the database and writes a heartbeat file
that the Docker healthcheck reads (see app/worker/healthcheck.py).
"""

import asyncio
import contextlib
import logging
import signal
import time

from app.core.db import ping_database
from app.worker.healthcheck import HEARTBEAT_FILE

logger = logging.getLogger("app.worker")
POLL_INTERVAL_S = 2.0


async def run() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    logger.info("worker started")
    while not stop.is_set():
        try:
            await ping_database()
            HEARTBEAT_FILE.write_text(str(time.time()))
        except Exception:
            logger.exception("worker: database unavailable")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=POLL_INTERVAL_S)
    logger.info("worker stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
