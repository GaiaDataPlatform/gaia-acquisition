#!/usr/bin/env python3
"""
scripts/migrate_pg_to_sqlite.py
================================
Migrates configuration data from PostgreSQL CSV exports to a fresh SQLite
database for gaia-acquisition v0.6.0.

Usage:
    python3 scripts/migrate_pg_to_sqlite.py \
        --sqlite          /tmp/gaia_migrate.db \
        --users           /tmp/pg_users.csv \
        --datasources     /tmp/pg_datasources.csv \
        --live-fields     /tmp/pg_live_fields.csv \
        --summary-rules   /tmp/pg_summary_rules.csv

All arguments except --sqlite are optional.
Missing files are silently skipped (useful for partial migrations).

The SQLite schema is read from db/init_sqlite.sql relative to this script.
"""

import argparse
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

SCHEMA = Path(__file__).parent.parent / "db" / "init_sqlite.sql"

# Role mapping: old PostgreSQL enum values → new SQLite values
ROLE_MAP = {
    "admin":           "admin",
    "chief_scientist": "chief_scientist",
    "capo_missione":   "chief_scientist",   # legacy rename
    "operator":        "operator",
    "operatore":       "operator",          # legacy rename
    "viewer":          "operator",          # viewer demoted to operator
}


def _open_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA.read_text())
    conn.commit()
    print(f"SQLite database initialised: {path}")
    return conn


def _is_true(val: str) -> int:
    return 1 if str(val).lower() in ("t", "true", "1", "yes") else 0


def _migrate_users(conn: sqlite3.Connection, csv_path: str) -> int:
    count = 0
    with open(csv_path, newline="") as fh:
        for row in csv.DictReader(fh):
            role = ROLE_MAP.get(row.get("role", "").strip(), "operator")
            conn.execute(
                """
                INSERT OR IGNORE INTO users
                    (id, username, display_name, email, password_hash,
                     role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["username"],
                    row.get("display_name") or row["username"],
                    row.get("email") or None,
                    row["password_hash"],
                    role,
                    _is_true(row.get("is_active", "t")),
                    row.get("created_at", ""),
                    row.get("updated_at", ""),
                ),
            )
            count += 1
    conn.commit()
    return count


def _migrate_datasources(conn: sqlite3.Connection, csv_path: str) -> int:
    count = 0
    with open(csv_path, newline="") as fh:
        for row in csv.DictReader(fh):
            # Strip CIDR suffix from PostgreSQL INET type (e.g. "192.168.1.1/32")
            host = str(row.get("host", "")).split("/")[0]
            conn.execute(
                """
                INSERT OR IGNORE INTO datasources
                    (id, name, description, protocol, host, port, parser_hint,
                     is_active, notes, runtime_status, last_seen_at, last_error,
                     msg_count_total, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["name"],
                    row.get("description") or None,
                    row.get("protocol", "udp_broadcast"),
                    host,
                    int(row.get("port", 0)),
                    row.get("parser_hint") or None,
                    _is_true(row.get("is_active", "t")),
                    row.get("notes") or None,
                    "unknown",   # reset runtime_status
                    None,        # last_seen_at
                    None,        # last_error
                    int(row.get("msg_count_total", 0)),
                    row.get("created_at", ""),
                    row.get("updated_at", ""),
                ),
            )
            count += 1
    conn.commit()
    return count


def _migrate_live_fields(conn: sqlite3.Connection, csv_path: str) -> int:
    conn.execute("DELETE FROM live_display_fields")
    count = 0
    with open(csv_path, newline="") as fh:
        for row in csv.DictReader(fh):
            conn.execute(
                "INSERT OR IGNORE INTO live_display_fields (id, position, channel, label) "
                "VALUES (?, ?, ?, ?)",
                (
                    int(row["id"]),
                    int(row.get("position", 0)),
                    row["channel"],
                    row.get("label") or row["channel"].split(".")[-1].capitalize(),
                ),
            )
            count += 1
    conn.commit()
    return count


def _migrate_summary_rules(conn: sqlite3.Connection, csv_path: str) -> int:
    count = 0
    with open(csv_path, newline="") as fh:
        for row in csv.DictReader(fh):
            # source_fields: PostgreSQL stores as TEXT[] e.g. {lat,lon,sog_knots}
            raw = row.get("source_fields", "[]")
            if raw.startswith("{"):
                fields = [f.strip().strip('"') for f in raw.strip("{}").split(",") if f.strip()]
            else:
                try:
                    fields = json.loads(raw)
                except json.JSONDecodeError:
                    fields = []

            conn.execute(
                """
                INSERT OR IGNORE INTO summary_rules
                    (id, name, description, source_measurement, source_fields,
                     source_filter, agg_function, agg_window, dest_measurement,
                     is_active, last_run_at, last_run_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(row["id"]),
                    row["name"],
                    row.get("description") or None,
                    row["source_measurement"],
                    json.dumps(fields),
                    row.get("source_filter") or None,
                    row.get("agg_function", "mean"),
                    row.get("agg_window", "1m"),
                    row["dest_measurement"],
                    _is_true(row.get("is_active", "t")),
                    row.get("last_run_at") or None,
                    row.get("last_run_status") or None,
                    row.get("created_at", ""),
                ),
            )
            count += 1
    conn.commit()
    return count


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Migrate gaia-acquisition config from PostgreSQL CSV exports to SQLite"
    )
    ap.add_argument("--sqlite",        required=True,  help="Output SQLite file path")
    ap.add_argument("--users",         default=None,   help="CSV from gaia.users export")
    ap.add_argument("--datasources",   default=None,   help="CSV from gaia.datasources export")
    ap.add_argument("--live-fields",   default=None,   help="CSV from gaia.live_display_fields export")
    ap.add_argument("--summary-rules", default=None,   help="CSV from gaia.summary_rules export")
    args = ap.parse_args()

    if os.path.exists(args.sqlite):
        print(f"WARNING: {args.sqlite} already exists — INSERT OR IGNORE, no overwrites.")

    conn    = _open_db(args.sqlite)
    results = {}

    def _run(label, path, fn):
        if path and os.path.exists(path):
            results[label] = fn(conn, path)
            print(f"  {label}: {results[label]} rows")
        else:
            print(f"  {label}: skipped (file not provided or not found)")

    _run("users",         args.users,         _migrate_users)
    _run("datasources",   args.datasources,   _migrate_datasources)
    _run("live_fields",   args.live_fields,   _migrate_live_fields)
    _run("summary_rules", args.summary_rules, _migrate_summary_rules)

    conn.close()

    print(f"\n=== Migration complete ===")
    print(f"Database: {args.sqlite}")
    print("Next step: see MIGRATION.md §Passo 4")


if __name__ == "__main__":
    main()
