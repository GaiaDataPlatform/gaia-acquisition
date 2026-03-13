"""
InfluxDB writer.

Writes to two buckets:
    gaia_raw  — every received NMEA sentence (raw string + metadata)
    gaia_live — parsed fields per measurement type

Uses the influxdb-client-python library in non-blocking (batch) mode.
Batch settings are tuned for the expected message rates on a research vessel
(~100-500 sentences/second at peak with all instruments active).
"""

import logging
from datetime import datetime
from typing import Any

from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import ASYNCHRONOUS

log = logging.getLogger("writer.influx")

# Batch write settings
# flush_interval: max milliseconds to wait before flushing a batch
# batch_size:     max number of points per batch
_BATCH_SIZE = 500
_FLUSH_INTERVAL_MS = 1000  # 1 second


class InfluxWriter:
    def __init__(
        self,
        url: str,
        token: str,
        org: str,
        bucket_raw: str,
        bucket_live: str,
    ):
        self._url   = url
        self._token = token
        self._org = org
        self._bucket_raw = bucket_raw
        self._bucket_live = bucket_live

        self._client = InfluxDBClient(url=url, token=token, org=org)

        # Asynchronous (batched) write API — non-blocking, retries on failure
        self._write_api = self._client.write_api(
            write_options=ASYNCHRONOUS,
        )

        log.info(
            "InfluxDB writer connected — url=%s org=%s raw=%s live=%s",
            url,
            org,
            bucket_raw,
            bucket_live,
        )

    def close(self):
        """Flush pending batches and close the connection."""
        self._write_api.close()
        self._client.close()
        log.info("InfluxDB writer closed")

    async def write_raw(
        self,
        raw: str,
        source_id: str,
        sentence_type: str,
        timestamp: datetime,
    ) -> None:
        """
        Write one NMEA raw sentence to the gaia_raw bucket.

        Measurement: nmea_raw
        Tags:        source_id, sentence_type
        Fields:      raw_sentence (string)
        """
        try:
            point = (
                Point("nmea_raw")
                .tag("source_id", source_id)
                .tag("sentence_type", sentence_type)
                .field("raw_sentence", raw)
                .time(timestamp, WritePrecision.NS)
            )
            self._write_api.write(bucket=self._bucket_raw, record=point)
        except Exception:
            log.exception("Failed to write raw sentence to InfluxDB")

    async def write_live(
        self,
        measurement: str,
        fields: dict[str, Any],
        source_id: str,
        sentence_type: str,
        timestamp: datetime,
    ) -> None:
        """
        Write parsed NMEA fields to the gaia_live bucket.

        Measurement: as returned by the parser (e.g. 'navigation', 'meteo', 'motion')
        Tags:        source_id, sentence_type
        Fields:      all entries in the fields dict
        """
        if not fields:
            return

        try:
            point = (
                Point(measurement)
                .tag("source_id", source_id)
                .tag("sentence_type", sentence_type)
                .time(timestamp, WritePrecision.NS)
            )
            for key, value in fields.items():
                # InfluxDB field types: float, int, str, bool
                # None values are skipped — InfluxDB does not support null fields
                if value is not None:
                    point = point.field(key, value)

            self._write_api.write(bucket=self._bucket_live, record=point)

        except Exception:
            log.exception(
                "Failed to write parsed fields to InfluxDB: measurement=%s fields=%s",
                measurement,
                fields,
            )
