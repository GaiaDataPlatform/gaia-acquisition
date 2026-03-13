"""
parsers/pfbox.py — FerryBox parser per sentenze $PFBOX

Formato:
    $PFBOX,Quality,Date,Time,Latitude,Longitude,...,*CS

Caratteristiche specifiche rispetto ai parser standard:
  - Numero di campi fisso: 60 dati + identificatore = 61 parti
  - Lat/Lon già in decimal degrees (NON usare nmea_lat/nmea_lon)
  - Sentinel 99999 / 99999.000 → campo omesso (None)
  - Valore "Inf" / "inf"       → campo omesso (None)
  - Date e Time (idx 2,3) saltati: il timestamp è quello di ricezione UDP
    registrato da InfluxDB in _time
"""

from __future__ import annotations

import logging
from typing import Any

from parsers import NmeaParserBase
from parsers.utils import validate_checksum, safe_float, safe_int

log = logging.getLogger(__name__)

# Numero atteso di parti (PFBOX + 60 campi dati)
_EXPECTED_PARTS = 61

# Valore sentinel del FerryBox — strumento non connesso
_SENTINEL = 99999.0
_SENTINEL_STR = {"99999", "99999.0", "99999.00", "99999.000"}


def _safe_ferrybox(val: str, cast: type = float) -> float | int | None:
    """
    Converte un campo PFBOX in float o int.
    Restituisce None per:
      - stringa vuota o solo spazi
      - sentinel 99999 (strumento non connesso)
      - "Inf" / "inf" / "nan" (valori non finiti)
    """
    v = val.strip()
    if not v:
        return None
    if v in _SENTINEL_STR:
        return None
    if v.lower() in ("inf", "-inf", "nan"):
        return None
    try:
        result = cast(v)
        # Blocco extra per float: rifiuta inf e nan anche se Python li accetta
        if cast is float and (result != result or result == float("inf") or result == float("-inf")):
            return None
        return result
    except (ValueError, TypeError):
        return None


def _sf(val: str) -> float | None:
    return _safe_ferrybox(val, float)


def _si(val: str) -> int | None:
    """Come _sf ma restituisce int. Passa per _safe_ferrybox per il sentinel check."""
    f = _safe_ferrybox(val, float)   # gestisce sentinel, Inf, empty
    if f is None:
        return None
    return int(f)


class PfboxParser(NmeaParserBase):
    """Parser per sentenze proprietarie $PFBOX del sistema FerryBox."""

    sentence_id: str = "PFBOX"
    measurement: str = "ferrybox"

    def parse(self, raw: str) -> dict[str, Any] | None:
        # ── 1. Checksum ──────────────────────────────────────────────────
        if not validate_checksum(raw):
            log.debug("PFBOX: checksum non valido → %s", raw[:40])
            return None

        # ── 2. Split ─────────────────────────────────────────────────────
        # Rimuove asterisco e checksum finale prima di splittare
        body = raw.lstrip("$!").split("*")[0]
        parts = body.split(",")

        if len(parts) < _EXPECTED_PARTS:
            log.debug(
                "PFBOX: campi insufficienti (%d < %d) → %s",
                len(parts), _EXPECTED_PARTS, raw[:40],
            )
            return None

        # ── 3. Parse campi ───────────────────────────────────────────────
        # Helper locale per leggere per indice (parts[0] == "PFBOX")
        def f(idx: int) -> str:
            return parts[idx]

        fields: dict[str, Any] = {}

        # — GPS / Navigazione (idx 1–11)
        _add(fields, "gps_quality",       _si(f(1)))
        # idx 2 = Date (YYYYMMDD) — saltato, usare _time di InfluxDB
        # idx 3 = Time (HHMMSS)   — saltato, usare _time di InfluxDB
        _add(fields, "lat",               _sf(f(4)))
        _add(fields, "lon",               _sf(f(5)))
        _add(fields, "speed_kn",          _sf(f(6)))
        _add(fields, "course_deg",        _sf(f(7)))
        _add(fields, "height_m",          _sf(f(8)))
        _add(fields, "hdop",              _sf(f(9)))
        _add(fields, "num_satellites",    _si(f(10)))
        _add(fields, "gps_error_m",       _sf(f(11)))

        # — Fluidica (idx 12–20)
        _add(fields, "pump_pressure_bar", _sf(f(12)))
        _add(fields, "flow_in_lmin",      _sf(f(13)))
        _add(fields, "flow_main_lmin",    _sf(f(14)))
        _add(fields, "flow_bypass1_lmin", _sf(f(15)))
        _add(fields, "flow_bypass2_lmin", _sf(f(16)))
        _add(fields, "flow_bypass3_lmin", _sf(f(17)))
        _add(fields, "tank_halffull",     _si(f(18)))
        _add(fields, "tank_full",         _si(f(19)))
        _add(fields, "leakage",           _si(f(20)))

        # — pH (idx 21–23)
        _add(fields, "ph",                _sf(f(21)))
        _add(fields, "ph_cell_mv",        _sf(f(22)))
        _add(fields, "ph_temp_c",         _sf(f(23)))

        # — SBE45 Termosalinometro (idx 24–27)
        _add(fields, "sbe45_temp_c",      _sf(f(24)))
        _add(fields, "sbe45_cond_mscm",   _sf(f(25)))
        _add(fields, "sbe45_salinity_psu",_sf(f(26)))
        _add(fields, "sbe45_sound_vel_ms",_sf(f(27)))

        # — SBE38 Temperatura remota (idx 28)
        _add(fields, "sbe38_temp_c",      _sf(f(28)))

        # — CO₂ FerryTech (idx 29–44) — spesso tutti sentinel
        _add(fields, "co2_p_ndir",          _sf(f(29)))
        _add(fields, "co2_p_in",            _sf(f(30)))
        _add(fields, "co2_state_zero",      _si(f(31)))
        _add(fields, "co2_state_flush",     _si(f(32)))
        _add(fields, "co2_signal_raw",      _sf(f(33)))
        _add(fields, "co2_signal_ref",      _sf(f(34)))
        _add(fields, "co2_t_sensor_c",      _sf(f(35)))
        _add(fields, "co2_signal_proc",     _sf(f(36)))
        _add(fields, "co2_conc_est_ppm",    _sf(f(37)))
        _add(fields, "co2_pco2_corr_uatm",  _sf(f(38)))
        _add(fields, "co2_xco2_corr_ppm",   _sf(f(39)))
        _add(fields, "co2_t_gas_c",         _sf(f(40)))
        _add(fields, "co2_rh_gas_pct",      _sf(f(41)))
        _add(fields, "co2_pco2_zero_uatm",  _sf(f(42)))
        _add(fields, "co2_pco2_flush_uatm", _sf(f(43)))
        _add(fields, "co2_pco2_comp_uatm",  _sf(f(44)))

        # — Optode ossigeno (idx 45–48)
        _add(fields, "optode_o2_umoll",     _sf(f(45)))
        _add(fields, "optode_airsat_pct",   _sf(f(46)))
        _add(fields, "optode_temp_c",       _sf(f(47)))
        _add(fields, "corr_o2_umoll",       _sf(f(48)))   # può essere "Inf" → None

        # — ECO (torbidità, clorofilla, CDOM) (idx 49–51)
        _add(fields, "eco_ntu",             _sf(f(49)))
        _add(fields, "eco_chla_ugL",        _sf(f(50)))
        _add(fields, "eco_cdom_ppb",        _sf(f(51)))

        # — HydroFIA (idx 52–60)
        _add(fields, "hydrofia_ph",         _sf(f(52)))
        _add(fields, "hydrofia_ph_ref",     _sf(f(53)))
        _add(fields, "hydrofia_ta_ph",      _sf(f(54)))
        _add(fields, "hydrofia_ta_ta",      _sf(f(55)))
        _add(fields, "hydrofia_ta_refta",   _sf(f(56)))
        _add(fields, "hydrofia_ta_temp_c",  _sf(f(57)))
        _add(fields, "hydrofia_ta_abs616",  _sf(f(58)))
        _add(fields, "hydrofia_acid_lvl",   _sf(f(59)))
        _add(fields, "hydrofia_ind_lvl",    _sf(f(60)))

        if not fields:
            log.warning("PFBOX: nessun campo valido estratto da %s", raw[:60])
            return None

        return fields


def _add(d: dict, key: str, val: Any) -> None:
    """Aggiunge key→val al dizionario solo se val non è None."""
    if val is not None:
        d[key] = val
