"""
Gaia Data Platform — Ingestor placeholder
Sostituito dall'implementazione completa in M2.
"""
import asyncio
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [ingestor-placeholder] %(message)s")
log = logging.getLogger(__name__)


async def main():
    log.info("Ingestor placeholder avviato. Implementazione completa in M2.")
    while True:
        await asyncio.sleep(60)
        log.info("Ingestor placeholder in attesa di M2...")


if __name__ == "__main__":
    asyncio.run(main())
