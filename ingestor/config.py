"""
Ingestor configuration loaded from environment variables.
All settings have sensible defaults where appropriate.
"""

import os
from dataclasses import dataclass


@dataclass
class Settings:
    # InfluxDB
    influxdb_url: str
    influxdb_token: str
    influxdb_org: str
    influxdb_bucket_live: str
    influxdb_bucket_raw: str

    # SQLite (shared volume with the API container)
    sqlite_path: str

    # Operational
    log_level: str
    # How often (seconds) to reload datasource config from SQLite
    config_poll_interval: int
    # Size of the internal async message queue (raw NMEA strings)
    queue_size: int
    # Timeout (seconds) waiting for data before re-checking shutdown flag
    recv_timeout: float


def load() -> Settings:
    return Settings(
        influxdb_url=os.environ["INFLUXDB_URL"],
        influxdb_token=os.environ["INFLUXDB_TOKEN"],
        influxdb_org=os.environ["INFLUXDB_ORG"],
        influxdb_bucket_live=os.environ.get("INFLUXDB_BUCKET_LIVE", "gaia_live"),
        influxdb_bucket_raw=os.environ.get("INFLUXDB_BUCKET_RAW", "gaia_raw"),
        sqlite_path=os.environ.get("SQLITE_PATH", "/data/gaia.db"),
        log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        config_poll_interval=int(os.environ.get("CONFIG_POLL_INTERVAL", "30")),
        queue_size=int(os.environ.get("QUEUE_SIZE", "10000")),
        recv_timeout=float(os.environ.get("RECV_TIMEOUT", "1.0")),
    )


# Module-level singleton — imported everywhere as `from config import settings`
settings = load()
