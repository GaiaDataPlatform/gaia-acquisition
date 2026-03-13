"""
Parser for $PCAMP — Campbell Scientific weather station (meteo).

Sentence format (8 numeric fields):
    $PCAMP,ws_avg,ws_max,pressure,humidity,wind_dir,solar_rad,air_temp,dew_point*XX

Field mapping (confirmed against Campbell CR800/CR1000 serial output format):
    [0] ws_avg      Wind speed average (m/s)
    [1] ws_max      Wind speed maximum gust (m/s)
    [2] pressure    Barometric pressure (hPa / mbar)
    [3] humidity    Relative humidity (%)
    [4] wind_dir    Wind direction (° true from North)
    [5] solar_rad   Solar radiation (W/m²)
    [6] air_temp    Air temperature (°C)
    [7] dew_point   Dew point temperature (°C)

Example:
    $PCAMP,12.582,13.6413,1008.967,78.652,260.5461,605.9165,3.099071,1.752219*7A

Note: Some Campbell configurations omit solar_rad or use different field order.
      If parsing fails (wrong number of fields), the sentence is stored raw only.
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


# (field_index_after_PCAMP, influx_field_name)
_FIELDS = [
    (1, "wind_speed_ms"),
    (2, "wind_speed_max_ms"),
    (3, "pressure_hpa"),
    (4, "rel_humidity"),
    (5, "wind_dir_true"),
    (6, "solar_radiation_wm2"),
    (7, "air_temp_c"),
    (8, "dew_point_c"),
]


class PcampParser(NmeaParserBase):
    """
    Parser for Campbell Scientific meteo station sentences ($PCAMP).

    sentence_id = "PCAMP" (exact match — proprietary, no talker prefix).
    measurement = "meteo"
    """
    sentence_id = "PCAMP"
    measurement = "meteo"

    def parse(self, raw: str) -> dict[str, Any] | None:
        if not validate_checksum(raw):
            return None

        body = raw.split("*")[0].lstrip("$")
        parts = body.split(",")

        # Need at least PCAMP + 8 fields
        if len(parts) < 9:
            return None

        fields: dict[str, Any] = {}
        for idx, influx_name in _FIELDS:
            v = _f(parts[idx])
            if v is not None:
                fields[influx_name] = v

        # Derived: wind speed in knots (for consistency with other meteo sources)
        ws = fields.get("wind_speed_ms")
        if ws is not None:
            fields["wind_speed_knots"] = round(ws / 0.514444, 3)

        return fields or None
