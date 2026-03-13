"""
Parser pipeline.

Auto-discovers all NmeaParserBase subclasses from the parsers package.
Routes each NMEA sentence to the matching parser using a two-level dispatch:
  1. Exact match on full sentence_id (e.g. "PSXN", "PCAMP")
  2. Wildcard suffix match (e.g. "*GGA" matches "GPGGA", "GNGGA", ...)

Adding a new sentence type:
  - For standard NMEA: add an entry to the _MAPPING table in standard.py
  - For proprietary/custom: create a new parser file (e.g. psxn.py) with a
    class that inherits NmeaParserBase — auto-discovered at startup.
"""

import importlib
import logging
import pkgutil
from typing import Any

import parsers as _pkg
from parsers import NmeaParserBase

log = logging.getLogger("parsers.pipeline")


def _load_all_parser_modules():
    """Import every module in the parsers package so subclasses register."""
    pkg_path = _pkg.__path__
    pkg_name = _pkg.__name__
    for _, module_name, _ in pkgutil.iter_modules(pkg_path):
        full_name = f"{pkg_name}.{module_name}"
        if full_name in (f"{pkg_name}.pipeline", f"{pkg_name}.utils",
                         f"{pkg_name}.__init__"):
            continue
        try:
            importlib.import_module(full_name)
            log.debug("Loaded parser module: %s", full_name)
        except ImportError as exc:
            log.error(
                "Could not import parser module %s: %s  "
                "(check that all requirements are installed)",
                full_name, exc,
            )
        except Exception as exc:
            log.warning("Unexpected error loading %s: %s", full_name, exc)


class ParserPipeline:
    def __init__(self):
        _load_all_parser_modules()

        self._exact: dict[str, NmeaParserBase] = {}
        self._wildcard: dict[str, NmeaParserBase] = {}

        for cls in NmeaParserBase.__subclasses__():
            sid = cls.sentence_id.upper()
            if sid.startswith("__"):   # skip internal sentinel classes
                continue
            instance = cls()
            if sid.startswith("*"):
                suffix = sid[1:]
                self._wildcard[suffix] = instance
            else:
                self._exact[sid] = instance

        log.info(
            "Parser pipeline ready — %d exact, %d wildcard",
            len(self._exact),
            len(self._wildcard),
        )
        if self._exact:
            log.info("  Exact:    %s", ", ".join(sorted(self._exact)))
        if self._wildcard:
            log.info("  Wildcard: %s", ", ".join(f"*{s}" for s in sorted(self._wildcard)))

    def parse(self, raw: str) -> dict[str, Any] | None:
        if not raw:
            return None
        try:
            body = raw.lstrip("$!").split(",")[0].upper()
        except Exception:
            return None

        sid = body.split("*")[0]

        parser = self._exact.get(sid)
        if parser is None:
            for suffix, wparser in self._wildcard.items():
                if sid.endswith(suffix):
                    parser = wparser
                    break

        if parser is None:
            log.debug("No parser for: %s", sid)
            return None

        try:
            fields = parser.parse(raw)
        except Exception:
            log.exception("Parser %s raised on: %r", sid, raw[:80])
            return None

        if fields is None:
            return None

        return {
            "sentence_type": sid,
            "measurement": parser.measurement,
            "fields": fields,
        }
