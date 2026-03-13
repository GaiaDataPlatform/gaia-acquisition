"""
UDP Adapter.

Listens on a UDP socket (broadcast or unicast) and puts received NMEA
sentences into the shared asyncio queue for the consumer loop.

Works with network_mode: host — binds to 0.0.0.0 on the given port and
accepts packets from the specified source host (or any host if host='').
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("adapter.udp")

# Maximum expected NMEA sentence length (bytes)
_MAX_DATAGRAM = 4096


class _UdpProtocol(asyncio.DatagramProtocol):
    """
    asyncio DatagramProtocol implementation.
    Filters by source IP if configured, decodes sentences and enqueues them.
    """

    def __init__(
        self,
        source_id: str,
        source_name: str,
        filter_host: str,
        queue: asyncio.Queue,
    ):
        self._source_id = source_id
        self._source_name = source_name
        # Normalize: empty string or "0.0.0.0" (any) means no IP filtering.
        # Also strips CIDR notation defensively in case it slips through.
        cleaned = filter_host.split("/")[0].strip() if filter_host else ""
        self._filter_host = "" if cleaned in ("", "0.0.0.0") else cleaned
        self._queue = queue
        self._transport: asyncio.BaseTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport):
        self._transport = transport
        sock = transport.get_extra_info("socket")
        local_addr = sock.getsockname() if sock else "unknown"
        log.info(
            "UDP socket READY — source=%s  local=%s  filter_host=%r",
            self._source_name, local_addr,
            self._filter_host if self._filter_host else "(any)",
        )
        self._pkt_count = 0

    def datagram_received(self, data: bytes, addr: tuple[str, int]):
        sender_ip, _ = addr

        # Optional host filter — skip packets from unexpected senders
        if self._filter_host and sender_ip != self._filter_host:
            return

        # Log first packet received (proof of life)
        self._pkt_count += 1
        if self._pkt_count == 1:
            log.info(
                "FIRST PACKET received — source=%s  from=%s  len=%d",
                self._source_name, sender_ip, len(data),
            )

        try:
            text = data.decode("ascii", errors="replace").strip()
        except Exception:
            log.warning("Could not decode datagram from %s", sender_ip)
            return

        # A single UDP datagram may contain multiple NMEA sentences separated by CRLF
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            # Basic sanity: NMEA sentences start with '$' or '!'
            if not (line.startswith("$") or line.startswith("!")):
                log.debug("Skipping non-NMEA line from %s: %r", sender_ip, line[:40])
                continue

            msg: dict[str, Any] = {
                "raw": line,
                "source_id": self._source_id,
                "source_name": self._source_name,
                "received_at": datetime.now(tz=timezone.utc),
            }

            try:
                self._queue.put_nowait(msg)
            except asyncio.QueueFull:
                log.warning(
                    "Queue full — dropping sentence from %s: %s",
                    self._source_name,
                    line[:60],
                )

    def error_received(self, exc: Exception):
        log.error("UDP error on source %s: %s", self._source_name, exc)

    def connection_lost(self, exc: Exception | None):
        if exc:
            log.warning("UDP connection lost for %s: %s", self._source_name, exc)


class UdpAdapter:
    """
    High-level adapter: creates the UDP socket and runs until cancelled.

    Args:
        source_id:   UUID string from gaia.datasources
        source_name: human-readable label for logging
        host:        source IP to filter on (empty / 0.0.0.0 = any)
        port:        UDP port to listen on
        queue:       shared asyncio.Queue for the consumer loop
    """

    def __init__(
        self,
        source_id: str,
        source_name: str,
        host: str,
        port: int,
        queue: asyncio.Queue,
    ):
        self._source_id = source_id
        self._source_name = source_name
        self._host = host
        self._port = port
        self._queue = queue

    async def run(self):
        loop = asyncio.get_running_loop()

        log.info(
            "UDP adapter starting — source: %s  filter_host: %s  port: %d",
            self._source_name,
            self._host or "any",
            self._port,
        )

        transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpProtocol(
                source_id=self._source_id,
                source_name=self._source_name,
                filter_host=self._host,
                queue=self._queue,
            ),
            local_addr=("0.0.0.0", self._port),
            allow_broadcast=True,
            reuse_port=True,
        )

        try:
            # Run forever — cancelled from engine when source is deactivated
            await asyncio.get_running_loop().create_future()
        finally:
            transport.close()
            log.info("UDP adapter stopped for source %s", self._source_name)
