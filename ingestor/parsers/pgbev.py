"""
Parser for $PGBEV — Gaia Blu proprietary event sentence.

Scopo: registrare eventi di campagna strutturati (inizio/fine cast, task, ecc.)
emessi da gaia-metadata o da strumenti di bordo via UDP.

Formato:
    $PGBEV,<timestamp>,<cruise>,<type>,<task>,<event>,<operator>*XX

Campi:
    timestamp   Data e ora UTC dell'evento (ISO-like: "2026-02-12 11:25:34")
    cruise      Identificativo campagna  (es. "EMSO26SA")
    type        Tipo di attività         (es. "CTD", "MULTIBEAM", "ROV")
    task        Nome del task            (es. "CAST", "SURVEY", "DIVE")
    event       Tipo evento              (es. "START", "END", "ABORT")
    operator    Operatore che ha emesso  (es. "r.demarco")

Esempio:
    $PGBEV,2026-02-12 11:25:34,EMSO26SA,CTD,CAST,START,r.demarco*24

Scritto in: gaia_live, measurement "event"

Note:
    - Il timestamp della sentenza viene memorizzato come field "event_time"
      (stringa ISO), distinto da _time che è il timestamp di ingestione.
    - Il checksum è verificato ma tollerato assente (sentenze generate
      internamente potrebbero ometterlo in fase di sviluppo).
    - operator è l'ultimo campo prima di *, quindi può contenere qualsiasi
      carattere eccetto virgola e asterisco.
"""
from __future__ import annotations

from typing import Any

from parsers import NmeaParserBase
from parsers.utils import validate_checksum


class PgbevParser(NmeaParserBase):
    """Parser per $PGBEV — eventi strutturati di campagna Gaia Blu."""

    sentence_id = "PGBEV"
    measurement = "event"

    def parse(self, raw: str) -> dict[str, Any] | None:
        # Checksum opzionale: se presente deve essere valido
        has_checksum = "*" in raw
        if has_checksum and not validate_checksum(raw):
            return None

        # Rimuovi checksum e spazi, poi tokenizza
        body = raw.split("*")[0].strip().lstrip("$")
        parts = body.split(",")

        # Atteso: PGBEV + 6 campi = 7 parti
        if len(parts) < 7:
            return None

        _, ts, cruise, ev_type, task, event, operator = parts[:7]

        fields: dict[str, Any] = {}

        if ts.strip():
            fields["event_time"] = ts.strip()
        if cruise.strip():
            fields["cruise"] = cruise.strip()
        if ev_type.strip():
            fields["type"] = ev_type.strip()
        if task.strip():
            fields["task"] = task.strip()
        if event.strip():
            fields["event"] = event.strip()
        if operator.strip():
            fields["operator"] = operator.strip()

        return fields if fields else None
