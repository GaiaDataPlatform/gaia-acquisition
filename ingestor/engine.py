"""
Ingestor engine.

Responsibilities:
  - Poll SQLite for active datasource configurations
  - Spawn / teardown UdpAdapter tasks dynamically
  - Route raw NMEA messages through the parser pipeline
  - Write results to InfluxDB
  - Update runtime_status / last_seen_at on datasources table
  - Emit periodic statistics
"""

import asyncio
import logging
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from config import settings
from adapters.udp import UdpAdapter
from parsers.pipeline import ParserPipeline
from writers.influx import InfluxWriter

log = logging.getLogger("engine")

_STATS_INTERVAL = 30      # seconds between stat log lines
_IDLE_THRESHOLD = 60      # seconds without data before marking source 'idle'


class IngestorEngine:
    def __init__(self):
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=settings.queue_size
        )
        self._adapters: dict[str, asyncio.Task] = {}  # source_id -> Task
        self._running = False
        self._pipeline = ParserPipeline()
        self._writer: InfluxWriter | None = None

        # Per-source message counters and last-seen timestamps
        self._source_last_seen: dict[str, datetime] = {}
        self._source_msg_count: dict[str, int] = defaultdict(int)

        # Stats window
        self._stats_window_start = time.monotonic()
        self._count_received: int = 0
        self._count_parsed: int = 0

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self):
        self._running = True

        self._writer = InfluxWriter(
            url=settings.influxdb_url,
            token=settings.influxdb_token,
            org=settings.influxdb_org,
            bucket_raw=settings.influxdb_bucket_raw,
            bucket_live=settings.influxdb_bucket_live,
        )

        # Reset all datasources to 'unknown' at startup
        async with aiosqlite.connect(settings.sqlite_path) as db:
            await db.execute("PRAGMA journal_mode = WAL")
            await db.execute(
                "UPDATE datasources SET runtime_status = 'unknown', last_error = NULL"
            )
            await db.commit()

        log.info("Connected to SQLite: %s", settings.sqlite_path)
        log.info(
            "Parser pipeline ready: %d exact, %d wildcard parsers",
            len(self._pipeline._exact),
            len(self._pipeline._wildcard),
        )

        await asyncio.gather(
            self._consumer_loop(),
            self._config_poll_loop(),
            self._stats_loop(),
        )

    async def shutdown(self):
        log.info("Shutdown requested")
        self._running = False
        for task in self._adapters.values():
            task.cancel()
        if self._adapters:
            await asyncio.gather(*self._adapters.values(), return_exceptions=True)
        if self._writer:
            self._writer.close()
        log.info("Ingestor stopped cleanly")

    # ------------------------------------------------------------------
    # Stats + status updater loop
    # ------------------------------------------------------------------

    async def _stats_loop(self):
        while self._running:
            await asyncio.sleep(_STATS_INTERVAL)
            elapsed = time.monotonic() - self._stats_window_start
            rate    = self._count_received / elapsed if elapsed > 0 else 0

            log.info(
                "=== INGESTOR STATS (last %.0fs) ===  "
                "received=%d  parsed=%d  rate=%.1f msg/s  "
                "active_adapters=%d  queue=%d",
                elapsed,
                self._count_received,
                self._count_parsed,
                rate,
                len(self._adapters),
                self._queue.qsize(),
            )

            now = datetime.now(tz=timezone.utc)

            try:
                async with aiosqlite.connect(settings.sqlite_path) as db:
                    await db.execute("PRAGMA journal_mode = WAL")
                    for sid, last_seen in self._source_last_seen.items():
                        age    = (now - last_seen).total_seconds()
                        status = "active" if age < _IDLE_THRESHOLD else "idle"
                        count  = self._source_msg_count[sid]
                        if count > 0:
                            log.info(
                                "  %-30s  %s  %d msg in window",
                                sid, status, count,
                            )
                        await db.execute(
                            """
                            UPDATE datasources SET
                                runtime_status  = ?,
                                last_seen_at    = ?,
                                msg_count_total = msg_count_total + ?
                            WHERE id = ?
                            """,
                            (
                                status,
                                last_seen.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                count,
                                sid,
                            ),
                        )
                        self._source_msg_count[sid] = 0
                    await db.commit()
            except Exception:
                log.exception("Error updating datasource status in SQLite")

            # Reset stats window
            self._count_received    = 0
            self._count_parsed      = 0
            self._stats_window_start = time.monotonic()

    # ------------------------------------------------------------------
    # Config polling
    # ------------------------------------------------------------------

    async def _config_poll_loop(self):
        log.info(
            "Config poll loop started (interval: %ds)",
            settings.config_poll_interval,
        )
        while self._running:
            try:
                await self._sync_adapters()
            except Exception:
                log.exception("Error syncing adapters from SQLite")
            await asyncio.sleep(settings.config_poll_interval)

    async def _sync_adapters(self):
        async with aiosqlite.connect(settings.sqlite_path) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA journal_mode = WAL")
            async with db.execute(
                "SELECT id, name, protocol, host, port, parser_hint "
                "FROM datasources WHERE is_active = 1"
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        active_ids  = {r["id"] for r in rows}
        current_ids = set(self._adapters.keys())

        # Stop deactivated adapters
        for source_id in current_ids - active_ids:
            log.info("Stopping adapter for %s", source_id)
            self._adapters[source_id].cancel()
            del self._adapters[source_id]

        # Start new adapters
        for row in rows:
            source_id = row["id"]
            if source_id not in self._adapters:
                # SQLite stores plain IP strings (no PostgreSQL CIDR prefix)
                host_str = str(row["host"]) if row["host"] else "0.0.0.0"
                log.info(
                    "Starting UDP adapter — name=%s  host=%s  port=%d",
                    row["name"], host_str, row["port"],
                )
                task = asyncio.create_task(
                    self._run_adapter(dict(row)),
                    name=f"adapter-{source_id}",
                )
                self._adapters[source_id] = task

        if not self._adapters:
            log.info("No active datasources — waiting")

    async def _run_adapter(self, source_cfg: dict):
        source_id = source_cfg["id"]
        host_str  = str(source_cfg.get("host") or "0.0.0.0")
        try:
            adapter = UdpAdapter(
                source_id=source_id,
                source_name=source_cfg["name"],
                host=host_str,
                port=int(source_cfg["port"]),
                queue=self._queue,
            )
            await adapter.run()
        except asyncio.CancelledError:
            log.debug("Adapter %s cancelled", source_id)
        except Exception as exc:
            log.exception("Adapter %s crashed: %s", source_id, exc)
            try:
                async with aiosqlite.connect(settings.sqlite_path) as db:
                    await db.execute("PRAGMA journal_mode = WAL")
                    await db.execute(
                        "UPDATE datasources SET runtime_status = 'error', last_error = ? "
                        "WHERE id = ?",
                        (str(exc)[:500], source_id),
                    )
                    await db.commit()
            except Exception:
                pass
        finally:
            self._adapters.pop(source_id, None)

    # ------------------------------------------------------------------
    # Consumer loop
    # ------------------------------------------------------------------

    async def _consumer_loop(self):
        log.info("Consumer loop started")
        while self._running:
            try:
                msg = await asyncio.wait_for(
                    self._queue.get(), timeout=settings.recv_timeout
                )
            except asyncio.TimeoutError:
                continue

            try:
                await self._process(msg)
            except Exception:
                log.exception("Error processing: %s", str(msg.get("raw", "?"))[:60])
            finally:
                self._queue.task_done()

        log.info("Consumer loop stopped")

    async def _process(self, msg: dict[str, Any]):
        raw         = msg["raw"]
        source_id   = msg["source_id"]
        source_name = msg.get("source_name", source_id)
        received_at = msg["received_at"]

        self._count_received += 1
        self._source_msg_count[source_id] += 1
        self._source_last_seen[source_id]  = received_at

        parsed        = self._pipeline.parse(raw)
        sentence_type = parsed.get("sentence_type", "UNKNOWN") if parsed else "UNKNOWN"

        await self._writer.write_raw(
            raw=raw,
            source_id=source_name,
            sentence_type=sentence_type,
            timestamp=received_at,
        )

        if parsed and parsed.get("fields"):
            self._count_parsed += 1
            await self._writer.write_live(
                measurement=parsed["measurement"],
                fields=parsed["fields"],
                source_id=source_name,
                sentence_type=sentence_type,
                timestamp=received_at,
            )
