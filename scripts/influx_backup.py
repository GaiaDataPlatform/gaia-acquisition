#!/usr/bin/env python3
"""
influx_backup.py — Nightly InfluxDB backup for gaia-acquisition
================================================================
Exports yesterday's data from every configured bucket to compressed CSV files,
then packages them into a single .tar.gz archive.

Usage:
    python influx_backup.py [--date YYYY-MM-DD] [--dry-run]

Configuration is read from environment variables (or a .env file placed
alongside this script).  See CONFIGURATION below.

Suggested scheduling
--------------------
  cron:
    0 1 * * * /usr/bin/python3 /opt/gaia/scripts/influx_backup.py >> /var/log/gaia_backup.log 2>&1

  systemd timer:
    see influx_backup.service / influx_backup.timer in this directory

Output layout
-------------
  <BACKUP_DIR>/
    YYYY-MM-DD/
      gaia_raw_YYYY-MM-DD.csv.gz
      gaia_live_YYYY-MM-DD.csv.gz
      gaia_summary_YYYY-MM-DD.csv.gz
      manifest.json
    YYYY-MM-DD.tar.gz        ← final archive (dir removed after packaging)
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import os
import shutil
import sys
import tarfile
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import urllib.request
import urllib.error

# ---------------------------------------------------------------------------
# CONFIGURATION  (all from environment / .env)
# ---------------------------------------------------------------------------
#
#  INFLUX_URL          InfluxDB base URL           default: http://localhost:8086
#  INFLUX_TOKEN        Admin token                  required
#  INFLUX_ORG          Organisation name            default: gaia-blu
#  INFLUX_BUCKETS      Comma-separated bucket list  default: gaia_raw,gaia_live,gaia_summary
#  BACKUP_DIR          Output directory             default: /unity/backup/ingestor
#  RETENTION_DAYS      Days to keep archives        default: 90  (0 = keep forever)
#  LOG_LEVEL           DEBUG / INFO / WARNING       default: INFO
#
# ---------------------------------------------------------------------------

def _env(key: str, default: str | None = None) -> str:
    val = os.environ.get(key, default)
    if val is None:
        raise SystemExit(f"ERROR: environment variable {key} is required but not set")
    return val


def _load_dotenv(script_dir: Path) -> None:
    """Load .env file from script directory if present (simple key=value parser)."""
    env_file = script_dir / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def _setup_logging(level: str) -> logging.Logger:
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        level=getattr(logging, level.upper(), logging.INFO),
    )
    return logging.getLogger("influx_backup")


# ---------------------------------------------------------------------------
# InfluxDB query helper
# ---------------------------------------------------------------------------

def _flux_query(url: str, token: str, org: str, flux: str, timeout: int = 120) -> bytes:
    """
    Execute a Flux query against InfluxDB and return the raw CSV response bytes.
    Raises urllib.error.HTTPError on non-2xx responses.
    """
    endpoint = f"{url.rstrip('/')}/api/v2/query?org={urllib.parse.quote(org)}"
    req = urllib.request.Request(
        endpoint,
        data=flux.encode(),
        headers={
            "Authorization": f"Token {token}",
            "Content-Type":  "application/vnd.flux",
            "Accept":        "application/csv",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


import urllib.parse   # noqa: E402 (must be after the function def uses it)


# ---------------------------------------------------------------------------
# Core backup logic
# ---------------------------------------------------------------------------

def _build_range_flux(bucket: str, start_str: str, stop_str: str) -> str:
    return f"""
from(bucket: "{bucket}")
  |> range(start: {start_str}, stop: {stop_str})
""".strip()


def backup_bucket(
    bucket: str,
    start_str: str,
    stop_str: str,
    out_dir: Path,
    date_str: str,
    url: str,
    token: str,
    org: str,
    log: logging.Logger,
    dry_run: bool,
) -> dict:
    """
    Export one bucket for the given time range to a gzip-compressed CSV file.
    Returns a manifest entry dict.
    """
    filename = f"{bucket}_{date_str}.csv.gz"
    out_path = out_dir / filename

    flux = _build_range_flux(bucket, start_str, stop_str)
    log.info("  Querying bucket '%s' [%s → %s]", bucket, start_str, stop_str)

    if dry_run:
        log.info("  [DRY-RUN] would write → %s", out_path)
        return {"bucket": bucket, "file": filename, "bytes_csv": 0, "bytes_gz": 0, "dry_run": True}

    t0 = time.perf_counter()
    try:
        csv_bytes = _flux_query(url, token, org, flux)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:400]
        log.error("  InfluxDB HTTP %s for bucket '%s': %s", exc.code, bucket, body)
        raise
    elapsed = time.perf_counter() - t0

    raw_size = len(csv_bytes)
    if raw_size == 0:
        log.warning("  Bucket '%s': no data for this period (empty response)", bucket)

    with gzip.open(out_path, "wb", compresslevel=6) as gz:
        gz.write(csv_bytes)

    gz_size = out_path.stat().st_size
    log.info(
        "  %-28s → %s  (raw %s, gz %s, %.1fs)",
        bucket, filename,
        _human(raw_size), _human(gz_size), elapsed,
    )
    return {
        "bucket":     bucket,
        "file":       filename,
        "bytes_csv":  raw_size,
        "bytes_gz":   gz_size,
        "elapsed_s":  round(elapsed, 2),
    }


def _human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def run_backup(
    target_date: date,
    url: str,
    token: str,
    org: str,
    buckets: list[str],
    backup_dir: Path,
    retention_days: int,
    log: logging.Logger,
    dry_run: bool,
) -> bool:
    """
    Run the full backup for target_date (defaults to yesterday).
    Returns True on success.
    """
    date_str   = target_date.isoformat()
    start_str  = f"{date_str}T00:00:00Z"
    stop_str   = f"{(target_date + timedelta(days=1)).isoformat()}T00:00:00Z"
    archive    = backup_dir / f"{date_str}.tar.gz"
    day_dir    = backup_dir / date_str

    log.info("=" * 64)
    log.info("Gaia InfluxDB nightly backup")
    log.info("  Date    : %s", date_str)
    log.info("  Range   : %s → %s", start_str, stop_str)
    log.info("  Buckets : %s", ", ".join(buckets))
    log.info("  Dest    : %s", backup_dir)
    if dry_run:
        log.info("  *** DRY-RUN mode — no files will be written ***")
    log.info("=" * 64)

    if archive.exists():
        log.warning("Archive already exists, skipping: %s", archive)
        return True

    if not dry_run:
        backup_dir.mkdir(parents=True, exist_ok=True)
        day_dir.mkdir(exist_ok=True)

    manifest = {
        "schema_version": 1,
        "backup_date":    date_str,
        "range_start":    start_str,
        "range_stop":     stop_str,
        "influx_url":     url,
        "influx_org":     org,
        "created_at":     datetime.now(timezone.utc).isoformat(),
        "buckets":        [],
    }

    success = True
    for bucket in buckets:
        try:
            entry = backup_bucket(
                bucket, start_str, stop_str, day_dir, date_str,
                url, token, org, log, dry_run,
            )
            manifest["buckets"].append(entry)
        except Exception as exc:
            log.error("  FAILED bucket '%s': %s", bucket, exc)
            manifest["buckets"].append({"bucket": bucket, "error": str(exc)})
            success = False

    if not dry_run:
        # Write manifest
        (day_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False)
        )
        # Package into tar.gz
        log.info("Packaging → %s", archive)
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(day_dir, arcname=date_str)
        # Remove staging dir
        shutil.rmtree(day_dir, ignore_errors=True)

        arch_size = archive.stat().st_size
        log.info("Archive ready: %s (%s)", archive, _human(arch_size))

    # Retention cleanup
    if retention_days > 0 and not dry_run:
        cutoff = date.today() - timedelta(days=retention_days)
        for old in sorted(backup_dir.glob("*.tar.gz")):
            try:
                old_date = date.fromisoformat(old.stem)
            except ValueError:
                continue
            if old_date < cutoff:
                log.info("Removing old archive (>%dd): %s", retention_days, old)
                old.unlink()

    log.info("Backup %s for %s", "COMPLETED" if success else "COMPLETED WITH ERRORS", date_str)
    return success


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    script_dir = Path(__file__).resolve().parent
    _load_dotenv(script_dir)

    parser = argparse.ArgumentParser(
        description="Nightly InfluxDB backup — gaia-acquisition"
    )
    parser.add_argument(
        "--date", metavar="YYYY-MM-DD",
        help="Target date to backup (default: yesterday)"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Query InfluxDB but do not write any files"
    )
    args = parser.parse_args(argv)

    log_level  = _env("LOG_LEVEL",     "INFO")
    log        = _setup_logging(log_level)

    url        = _env("INFLUX_URL",    "http://localhost:8086")
    token      = _env("INFLUX_TOKEN")
    org        = _env("INFLUX_ORG",    "gaia-blu")
    buckets    = [b.strip() for b in
                  _env("INFLUX_BUCKETS", "gaia_raw,gaia_live,gaia_summary").split(",")
                  if b.strip()]
    backup_dir = Path(_env("BACKUP_DIR", "/unity/backup/ingestor"))
    retention  = int(_env("RETENTION_DAYS", "90"))

    if args.date:
        try:
            target_date = date.fromisoformat(args.date)
        except ValueError:
            log.error("Invalid date format '%s' — use YYYY-MM-DD", args.date)
            return 1
    else:
        target_date = date.today() - timedelta(days=1)

    ok = run_backup(
        target_date, url, token, org, buckets, backup_dir, retention, log,
        dry_run=args.dry_run,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
