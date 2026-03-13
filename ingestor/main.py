"""
Gaia Data Platform — NMEA Ingestor
Entry point: starts the ingestor engine and all configured source adapters.
"""

import asyncio
import logging
import signal
import sys

from config import settings
from engine import IngestorEngine

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
    stream=sys.stdout,
)

log = logging.getLogger("main")


async def run():
    engine = IngestorEngine()

    # Graceful shutdown on SIGTERM / SIGINT
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(engine.shutdown()))

    log.info("Starting Gaia Data Platform Ingestor")
    await engine.start()


if __name__ == "__main__":
    asyncio.run(run())
