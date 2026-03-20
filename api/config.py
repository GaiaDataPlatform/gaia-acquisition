"""API configuration — loaded from environment variables."""
import os
from dataclasses import dataclass


@dataclass
class Settings:
    # SQLite (shared Docker volume between acq-api and ingestor)
    sqlite_path:   str   # path to the .db file, default /data/gaia.db
    sqlite_schema: str   # path to init_sqlite.sql, applied at startup
    # InfluxDB
    influxdb_url:         str
    influxdb_token:       str
    influxdb_org:         str
    influxdb_bucket_live: str
    influxdb_bucket_raw:  str
    # Web / auth
    secret_key:      str
    debug:           bool
    session_max_age: int


def load() -> Settings:
    return Settings(
        sqlite_path   = os.environ.get("SQLITE_PATH",   "/data/gaia.db"),
        sqlite_schema = os.environ.get("SQLITE_SCHEMA", "/app/db/init_sqlite.sql"),
        influxdb_url         = os.environ["INFLUXDB_URL"],
        influxdb_token       = os.environ["INFLUXDB_TOKEN"],
        influxdb_org         = os.environ["INFLUXDB_ORG"],
        influxdb_bucket_live = os.environ.get("INFLUXDB_BUCKET_LIVE", "gaia_live"),
        influxdb_bucket_raw  = os.environ.get("INFLUXDB_BUCKET_RAW",  "gaia_raw"),
        secret_key      = os.environ["SECRET_KEY"],
        debug           = os.environ.get("DEBUG", "false").lower() == "true",
        session_max_age = int(os.environ.get("SESSION_MAX_AGE", str(8 * 3600))),
    )


settings = load()
