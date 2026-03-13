"""
Parser for $PSXN — Kongsberg/Seatex Seapath proprietary sentences.

Subtypes handled:
    $PSXN,23,roll,pitch,heading,heave*XX
        motion: roll°, pitch°, heading_true°, heave_m

    $PSXN,24,vx,vy,vz,?*XX
        motion: vel_x, vel_y, vel_z (m/s) — sensor velocity in 3D space

    $PSXN,26,...  (lever arm definitions — static config, not parsed as fields)

Subtypes NOT handled (returned as None → stored raw only):
    $PSXN,20 — system status
    $PSXN,26 — lever arm geometry (labels are strings, not numeric)

Reference: Kongsberg Seapath Binary and NMEA Output Formats, document 304458
"""
from __future__ import annotations

from typing import Any

from parsers import NmeaParserBase
from parsers.utils import validate_checksum


def _f(s: str) -> float | None:
    try:
        return float(s) if s.strip() else None
    except ValueError:
        return None


class PsxnParser(NmeaParserBase):
    """
    Handles all $PSXN,XX subtypes.

    sentence_id = "PSXN" (exact match — no talker prefix wildcard needed
    because proprietary sentences always start $P).
    """
    sentence_id = "PSXN"
    measurement = "motion"   # default; subtypes share motion measurement

    def parse(self, raw: str) -> dict[str, Any] | None:
        if not validate_checksum(raw):
            return None

        # Strip $, checksum, split on comma
        body = raw.split("*")[0].lstrip("$")
        parts = body.split(",")

        # parts[0]="PSXN", parts[1]=subtype
        if len(parts) < 2:
            return None

        subtype = parts[1].strip()

        if subtype == "23":
            # Attitude output
            # $PSXN,23,roll,pitch,heading,heave*XX
            if len(parts) < 6:
                return None
            fields: dict[str, Any] = {}
            for key, idx in [("roll", 2), ("pitch", 3),
                              ("heading_true", 4), ("heave", 5)]:
                v = _f(parts[idx])
                if v is not None:
                    fields[key] = v
            return fields or None

        elif subtype == "24":
            # Sensor velocity
            # $PSXN,24,vx,vy,vz[,extra]*XX
            if len(parts) < 5:
                return None
            fields = {}
            for key, idx in [("vel_x", 2), ("vel_y", 3), ("vel_z", 4)]:
                v = _f(parts[idx])
                if v is not None:
                    fields[key] = v
            return fields or None

        # subtype 20 (status), 26 (lever arm config): raw stored, no live fields
        return None
