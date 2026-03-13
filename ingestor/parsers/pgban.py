"""
Parser for $PGBAN — Gaia Blu proprietary annotation sentence.

Scopo: registrare annotazioni testuali libere (warning, note operative,
notifiche da strumenti) emesse da gaia-metadata, strumenti di bordo,
o operatori via UDP.

Formato:
    $PGBAN,<timestamp>,<level>,<description>,<operator>*XX

Campi:
    timestamp   Data e ora UTC dell'annotazione (es. "2026-02-12 11:25:34")
    level       Livello/categoria (es. "INFO", "WARNING", "ERROR", "NOTE")
    description Testo libero — PUÒ contenere virgole interne
    operator    Sorgente o autore dell'annotazione (es. "r.demarco", "FerryBox")

Esempio:
    $PGBAN,2026-02-12 11:25:34,WARNING,Ferrybox: low level of reagents, FerryBox*11
    $PGBAN,2026-02-12 11:27:00,INFO,CTD cast #12 started at 40.84N 14.27E,r.demarco*3F

Scritto in: gaia_live, measurement "annotation"

Note:
    - La description è ricostruita unendo tutti i campi tra level e operator,
      consentendo virgole nel testo (pattern: parts[3:-1] + separatore).
    - operator è il campo immediatamente precedente al checksum (*XX).
    - Il checksum è verificato ma tollerato assente.
    - _time è il timestamp di ingestione; "annotation_time" è il timestamp
      dichiarato nella sentenza.
"""
from __future__ import annotations

from typing import Any

from parsers import NmeaParserBase
from parsers.utils import validate_checksum

# Livelli riconosciuti — altri valori sono accettati come stringa libera
_KNOWN_LEVELS = {"INFO", "WARNING", "ERROR", "NOTE", "DEBUG", "CRITICAL"}


class PgbanParser(NmeaParserBase):
    """Parser per $PGBAN — annotazioni testuali Gaia Blu."""

    sentence_id = "PGBAN"
    measurement = "annotation"

    def parse(self, raw: str) -> dict[str, Any] | None:
        has_checksum = "*" in raw
        if has_checksum and not validate_checksum(raw):
            return None

        body = raw.split("*")[0].strip().lstrip("$")
        parts = body.split(",")

        # Minimo: PGBAN + timestamp + level + description + operator = 5 parti
        if len(parts) < 5:
            return None

        # parts[0] = "PGBAN"
        ts       = parts[1].strip()
        level    = parts[2].strip()
        operator = parts[-1].strip()

        # La description occupa tutto lo spazio tra level e operator
        # (gestisce virgole interne al testo)
        if len(parts) > 5:
            description = ",".join(parts[3:-1]).strip()
        else:
            description = parts[3].strip()

        fields: dict[str, Any] = {}

        if ts:
            fields["annotation_time"] = ts
        if level:
            fields["level"] = level.upper() if level.upper() in _KNOWN_LEVELS else level
        if description:
            fields["description"] = description
        if operator:
            fields["operator"] = operator

        return fields if fields else None
