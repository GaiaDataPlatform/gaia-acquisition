"""
Generic parser for standard NMEA 0183 sentences via pynmea2.

Handles all sentence types known to pynmea2 (GGA, HDT, VTG, ROT, MDA,
MWV, ZDA, RMC, GLL, THS, PASHR, ...).  For each sentence type, a mapping
table defines which pynmea2 attributes to extract and how to rename them
for InfluxDB.

Custom/proprietary sentences not in pynmea2 (PSXN, PCAMP, ...) have their
own dedicated parser files and are NOT handled here.
"""
from __future__ import annotations

import logging
from typing import Any

import pynmea2

from parsers import NmeaParserBase

log = logging.getLogger("parsers.standard")


# ---------------------------------------------------------------------------
# Mapping table
# sentence_suffix -> (measurement, {pynmea2_attr: influx_field_name | None})
#
# None as influx_field_name means "skip this field" (kept in mapping for
# documentation purposes or when handled by special-case code below).
# ---------------------------------------------------------------------------
_MAPPING: dict[str, tuple[str, dict[str, str | None]]] = {
    # ── Navigation ──────────────────────────────────────────────────────────
    "GGA": ("navigation", {
        "latitude":       "lat",
        "longitude":      "lon",
        "gps_qual":       "fix_quality",
        "num_sats":       "num_satellites",
        "horizontal_dil": "hdop",
        "altitude":       "altitude_m",
    }),
    "GLL": ("navigation", {
        "latitude":  "lat",
        "longitude": "lon",
    }),
    "RMC": ("navigation", {
        "latitude":       "lat",
        "longitude":      "lon",
        "spd_over_grnd":  "sog_knots",
        "true_course":    "cog_true",
    }),
    "VTG": ("navigation", {
        "true_track":          "cog_true",
        "spd_over_grnd_kts":   "sog_knots",
        "spd_over_grnd_kmph":  "sog_kmh",
    }),
    "HDT": ("navigation", {
        "heading": "heading_true",
    }),
    "THS": ("navigation", {
        "heading": "heading_true",
    }),
    "GNS": ("navigation", {
        "latitude":  "lat",
        "longitude": "lon",
    }),
    # ── Motion ──────────────────────────────────────────────────────────────
    "ROT": ("motion", {
        "rate_of_turn": "rate_of_turn",
    }),
    # PASHR,ATT — proprietary but supported by pynmea2
    # pynmea2 parses it as sentence_type="PASH" subtype "R"
    # The attributes differ per pynmea2 version; use getattr with fallback.
    "PASHR": ("motion", {
        "roll":        "roll",
        "pitch":       "pitch",
        "heading":     "heading_true",   # true heading
        "heave":       "heave",
    }),
    # ── Meteo ───────────────────────────────────────────────────────────────
    "MWV": ("meteo", {
        "wind_angle":      "wind_angle",
        "wind_speed":      "wind_speed_raw",  # unit varies, see special handling
        "wind_speed_units": None,              # used in special handling
    }),
    "MDA": ("meteo", {
        "b_pressure_bar":     None,           # -> converted to hPa below
        "air_temp":           "air_temp_c",
        "water_temp":         "water_temp_c",
        "rel_humidity":       "rel_humidity",
        "wind_direction_true": "wind_dir_true",
        "wind_speed_knots":   "wind_speed_knots",
        "wind_speed_ms":      "wind_speed_ms",
    }),
    # ── Time sync ───────────────────────────────────────────────────────────
    "ZDA": ("timesync", {
        "day":   "utc_day",
        "month": "utc_month",
        "year":  "utc_year",
        # timestamp is a datetime.time — split into components below
        "timestamp": None,
    }),
}

# Sentence types where wildcard matching is used (any talker prefix)
_WILDCARD_TYPES = set(_MAPPING.keys())


def _safe_float(val: Any) -> float | None:
    """Convert a pynmea2 attribute value to float, returning None on failure."""
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _safe_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


class StandardNmeaParser(NmeaParserBase):
    """
    Single parser class that handles all pynmea2-supported sentence types.

    Uses sentence_id = "*MULTI" as a sentinel — the pipeline cannot route
    via this; instead StandardNmeaParser is instantiated ONCE and its
    parse() is called directly from a wrapper that matches on sentence suffix.

    We register one StandardNmeaParser instance per sentence type in the
    pipeline via the _StandardProxy helper below.
    """

    sentence_id = "__STANDARD__"   # never matched by pipeline — see proxy below
    measurement = "navigation"     # overridden per-sentence

    def parse(self, raw: str) -> dict[str, Any] | None:
        raise NotImplementedError("Use _StandardProxy instances instead")

    def parse_for(self, suffix: str, raw: str) -> tuple[str, dict[str, Any]] | None:
        """
        Parse raw sentence for a known suffix.
        Returns (measurement, fields) or None.
        """
        measurement, field_map = _MAPPING[suffix]

        try:
            msg = pynmea2.parse(raw, check=False)
        except pynmea2.ParseError as exc:
            log.debug("pynmea2 ParseError for %s: %s", suffix, exc)
            return None

        fields: dict[str, Any] = {}

        for attr, influx_name in field_map.items():
            if influx_name is None:
                continue   # skip / handled in special cases

            val = getattr(msg, attr, None)
            f = _safe_float(val)
            if f is not None:
                fields[influx_name] = f
            else:
                i = _safe_int(val)
                if i is not None:
                    fields[influx_name] = i

        # ── Special cases ──────────────────────────────────────────────────

        if suffix == "MDA":
            # b_pressure_bar → hPa (1 bar = 1000 hPa)
            bbar = getattr(msg, "b_pressure_bar", None)
            if bbar:
                p = _safe_float(bbar)
                if p is not None:
                    fields["pressure_hpa"] = round(p * 1000.0, 3)

        elif suffix == "MWV":
            # Normalize wind speed to m/s and knots regardless of input unit
            raw_spd = _safe_float(getattr(msg, "wind_speed", None))
            unit = getattr(msg, "wind_speed_units", "").upper()
            if raw_spd is not None:
                if unit == "N":   # knots
                    fields["wind_speed_knots"] = raw_spd
                    fields["wind_speed_ms"] = round(raw_spd * 0.514444, 3)
                elif unit == "M":  # m/s
                    fields["wind_speed_ms"] = raw_spd
                    fields["wind_speed_knots"] = round(raw_spd / 0.514444, 3)
                elif unit == "K":  # km/h
                    fields["wind_speed_ms"] = round(raw_spd / 3.6, 3)
                    fields["wind_speed_knots"] = round(raw_spd / 1.852, 3)
            # Remove the intermediate raw field
            fields.pop("wind_speed_raw", None)

        elif suffix == "ZDA":
            ts = getattr(msg, "timestamp", None)
            if ts is not None:
                try:
                    fields["utc_hour"]   = int(ts.hour)
                    fields["utc_minute"] = int(ts.minute)
                    fields["utc_second"] = float(ts.second) + ts.microsecond / 1e6
                except AttributeError:
                    pass

        elif suffix == "PASHR":
            # pynmea2 PASHR attribute names vary — try multiple
            for attr, influx_name in [
                ("roll", "roll"), ("pitch", "pitch"),
                ("heading", "heading_true"), ("heave", "heave"),
            ]:
                val = getattr(msg, attr, None)
                f = _safe_float(val)
                if f is not None:
                    fields[attr if influx_name == attr else influx_name] = f

        return (measurement, fields) if fields else None


# ---------------------------------------------------------------------------
# _StandardProxy: one thin NmeaParserBase subclass per sentence type.
# The pipeline auto-discovers these at import time.
# ---------------------------------------------------------------------------

_SHARED = StandardNmeaParser()


def _make_proxy(suffix: str, measurement: str) -> type:
    """Dynamically create a NmeaParserBase subclass for one sentence suffix."""

    class _Proxy(NmeaParserBase):
        sentence_id = f"*{suffix}"
        __doc__ = f"Auto-generated proxy for *{suffix} via pynmea2."

        def parse(self, raw: str) -> dict[str, Any] | None:
            result = _SHARED.parse_for(suffix, raw)
            if result is None:
                return None
            _meas, fields = result
            return fields

    _Proxy.__name__ = f"{suffix}Parser"
    _Proxy.__qualname__ = f"{suffix}Parser"
    _Proxy.measurement = measurement  # type: ignore[attr-defined]
    return _Proxy


# Instantiate one proxy per sentence type — auto-discovered by pipeline
_proxies: list[NmeaParserBase] = []
for _suffix, (_meas, _) in _MAPPING.items():
    _cls = _make_proxy(_suffix, _meas)
    _inst = _cls()
    _proxies.append(_inst)
