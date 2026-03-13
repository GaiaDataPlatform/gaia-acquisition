#!/usr/bin/env python3
"""
smoke_test.py — End-to-end smoke test for gaia-acquisition
===========================================================
Inietta sentenze NMEA di test via UDP e verifica che arrivino
in InfluxDB nei bucket gaia_raw e gaia_live.

Prerequisiti:
    - Stack Docker gaia-acquisition in esecuzione
    - Almeno una datasource configurata su UDP (usa la porta indicata in --port)
    - Variabili d'ambiente (o .env) con INFLUXDB_URL e INFLUXDB_TOKEN

Uso:
    python3 tests/smoke_test.py [--host HOST] [--port PORT] [--wait SECONDI]

Esempio:
    python3 tests/smoke_test.py --host localhost --port 10110 --wait 5
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path


# ── Defaults ────────────────────────────────────────────────────────────────
DEFAULT_HOST  = "localhost"
DEFAULT_PORT  = 10110          # standard NMEA UDP port
DEFAULT_WAIT  = 6              # seconds to wait for ingestor processing
DEFAULT_INFLUX_URL   = "http://localhost:8086"
DEFAULT_INFLUX_ORG   = "gaia-blu"

# ── Test sentences (realistic, checksums verified) ──────────────────────────
def _cs(body: str) -> str:
    xor = 0
    for c in body: xor ^= ord(c)
    return f"{xor:02X}"

_SMOKE_TAG = f"SMOKE{int(time.time()) % 10000:04d}"   # unique per run

def _sentences() -> list[str]:
    ts = datetime.now(timezone.utc).strftime("%H%M%S.00")
    date = datetime.now(timezone.utc)
    sentences = []

    # GGA navigation
    body = f"GPGGA,{ts},4421.4369,N,01229.3754,E,1,08,0.9,10.2,M,48.0,M,,"
    sentences.append(f"${body}*{_cs(body)}")

    # HDT heading
    body = f"GPHDT,270.5,T"
    sentences.append(f"${body}*{_cs(body)}")

    # PSXN motion
    body = f"PSXN,23,-0.50,1.20,270.10,-0.03"
    sentences.append(f"${body}*{_cs(body)}")

    # PCAMP meteo (Campbell)
    body = "PCAMP,5.000,6.000,1013.250,65.000,180.000,200.000,15.000,10.000"
    sentences.append(f"${body}*{_cs(body)}")

    # ZDA timesync
    body = f"GPZDA,{ts},{date.day:02d},{date.month:02d},{date.year},00,00"
    sentences.append(f"${body}*{_cs(body)}")

    return sentences


# ── InfluxDB query helper ───────────────────────────────────────────────────

def _flux_query(url: str, token: str, org: str, flux: str) -> dict:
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
    with urllib.request.urlopen(req, timeout=15) as resp:
        return {"status": resp.status, "body": resp.read().decode()}


def _count_records(url: str, token: str, org: str, bucket: str, measurement: str, minutes: int = 2) -> int:
    flux = f"""
from(bucket: "{bucket}")
  |> range(start: -{minutes}m)
  |> filter(fn: (r) => r["_measurement"] == "{measurement}")
  |> count()
  |> sum()
"""
    try:
        result = _flux_query(url, token, org, flux)
        if result["status"] != 200:
            return -1
        # Count non-empty data lines (not headers, not empty)
        lines = [l for l in result["body"].splitlines() if l and not l.startswith(",result")]
        # A count query returns the number in the _value column
        for line in lines:
            parts = line.split(",")
            if len(parts) > 5:
                try:
                    return int(parts[-1].strip())
                except ValueError:
                    pass
        return 0
    except Exception as e:
        print(f"  [InfluxDB query error: {e}]")
        return -1


def _check_raw_recent(url: str, token: str, org: str, minutes: int = 2) -> int:
    flux = f"""
from(bucket: "gaia_raw")
  |> range(start: -{minutes}m)
  |> filter(fn: (r) => r["_measurement"] == "nmea_raw")
  |> count()
"""
    try:
        result = _flux_query(url, token, org, flux)
        lines = [l for l in result["body"].splitlines() if l and not l.startswith(",result") and not l.startswith("#")]
        count = 0
        for line in lines:
            parts = line.split(",")
            if len(parts) > 5:
                try:
                    count += int(parts[-1].strip())
                except ValueError:
                    pass
        return count
    except Exception as e:
        return -1


# ── Main ────────────────────────────────────────────────────────────────────

def run_smoke(host: str, port: int, wait: int, influx_url: str, influx_token: str, influx_org: str) -> bool:
    print("=" * 60)
    print("  Gaia Acquisition — Smoke Test")
    print(f"  Target: UDP {host}:{port}")
    print(f"  InfluxDB: {influx_url} / org={influx_org}")
    print(f"  Wait: {wait}s")
    print("=" * 60)

    results = {}

    # ── Step 1: API health check ────────────────────────────────────────
    print("\n[1/4] API health check ... ", end="", flush=True)
    try:
        req = urllib.request.Request(
            f"http://{host}:8080/health",
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode()
            if resp.status == 200:
                print(f"OK  (HTTP {resp.status})")
                results["api_health"] = True
            else:
                print(f"FAIL  (HTTP {resp.status})")
                results["api_health"] = False
    except Exception as e:
        print(f"FAIL  ({e})")
        results["api_health"] = False

    # ── Step 2: InfluxDB connectivity ───────────────────────────────────
    print("[2/4] InfluxDB connectivity ... ", end="", flush=True)
    try:
        req = urllib.request.Request(
            f"{influx_url}/health",
            headers={"Authorization": f"Token {influx_token}"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
            if data.get("status") == "pass":
                print(f"OK  (InfluxDB {data.get('version','?')})")
                results["influxdb_health"] = True
            else:
                print(f"FAIL  (status={data.get('status')})")
                results["influxdb_health"] = False
    except Exception as e:
        print(f"FAIL  ({e})")
        results["influxdb_health"] = False

    # ── Step 3: Inject test sentences ──────────────────────────────────
    sentences = _sentences()
    print(f"[3/4] Injecting {len(sentences)} test sentences via UDP {host}:{port} ...")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sent_count = 0
    for s in sentences:
        try:
            data = (s + "\r\n").encode("ascii")
            sock.sendto(data, (host, port))
            print(f"  → {s[:60]}")
            sent_count += 1
            time.sleep(0.05)
        except Exception as e:
            print(f"  ERROR sending: {e}")
    sock.close()
    results["sentences_sent"] = sent_count

    print(f"  Waiting {wait}s for ingestor processing ... ", end="", flush=True)
    time.sleep(wait)
    print("done")

    # ── Step 4: Verify data arrived in InfluxDB ─────────────────────────
    print("[4/4] Verifying data in InfluxDB ...")
    checks = [
        ("gaia_raw",  "nmea_raw",   "Raw sentences stored"),
        ("gaia_live", "navigation", "Navigation fields parsed"),
        ("gaia_live", "motion",     "Motion fields parsed"),
        ("gaia_live", "meteo",      "Meteo fields parsed"),
        ("gaia_live", "timesync",   "Timesync fields parsed"),
    ]
    all_ok = True
    for bucket, measurement, label in checks:
        count = _count_records(influx_url, influx_token, influx_org, bucket, measurement)
        if count > 0:
            print(f"  ✓  {label:<35} ({count} records in last 2 min)")
            results[f"{bucket}/{measurement}"] = count
        elif count == 0:
            print(f"  ✗  {label:<35} (0 records — check parser or datasource)")
            results[f"{bucket}/{measurement}"] = 0
            all_ok = False
        else:
            print(f"  ?  {label:<35} (query error — check InfluxDB token/org)")
            results[f"{bucket}/{measurement}"] = -1

    # ── Summary ─────────────────────────────────────────────────────────
    print()
    print("=" * 60)
    if results.get("api_health") and results.get("influxdb_health") and all_ok:
        print("  RESULT: ALL CHECKS PASSED ✓")
        print("  Stack is fully operational.")
    else:
        print("  RESULT: SOME CHECKS FAILED ✗")
        failed = [k for k, v in results.items() if v is False or v == 0]
        print(f"  Failed: {', '.join(failed)}")
        print()
        print("  Troubleshooting hints:")
        if not results.get("api_health"):
            print("    - API unreachable: docker compose ps acq-api nginx")
        if not results.get("influxdb_health"):
            print("    - InfluxDB unreachable: docker compose ps influxdb")
            print("    - Check INFLUXDB_TOKEN and INFLUXDB_URL")
        if results.get("sentences_sent", 0) > 0 and results.get("gaia_raw/nmea_raw", -1) == 0:
            print("    - Sentences sent but not stored: check datasource port config")
            print("    - Verify the ingestor is listening: docker logs gaia-acq-ingestor")
    print("=" * 60)
    return all_ok


def _load_dotenv():
    env = Path(__file__).parent.parent / ".env"
    if not env.exists():
        env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Gaia Acquisition smoke test")
    parser.add_argument("--host",  default=DEFAULT_HOST,  help="Host (default: localhost)")
    parser.add_argument("--port",  type=int, default=DEFAULT_PORT, help="UDP port (default: 10110)")
    parser.add_argument("--wait",  type=int, default=DEFAULT_WAIT, help="Seconds to wait (default: 6)")
    parser.add_argument("--influx-url",   default=os.environ.get("INFLUX_URL", DEFAULT_INFLUX_URL))
    parser.add_argument("--influx-token", default=os.environ.get("INFLUX_TOKEN") or os.environ.get("INFLUXDB_ADMIN_TOKEN"))
    parser.add_argument("--influx-org",   default=os.environ.get("INFLUX_ORG", DEFAULT_INFLUX_ORG))
    args = parser.parse_args()

    if not args.influx_token:
        print("ERROR: INFLUXDB_ADMIN_TOKEN not set (use --influx-token or set env var)")
        sys.exit(2)

    ok = run_smoke(args.host, args.port, args.wait, args.influx_url, args.influx_token, args.influx_org)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
