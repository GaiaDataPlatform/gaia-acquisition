"""
Parsers package.

Each NMEA sentence type has a dedicated parser class that inherits from
NmeaParserBase. The pipeline auto-discovers all subclasses at import time.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any


class NmeaParserBase(ABC):
    """
    Base class for all NMEA sentence parsers.

    Subclasses must define:
        sentence_id  (str): the talker+sentence identifier, e.g. "GPGGA".
                            Use "*GGA" as a wildcard to match any talker prefix.
        measurement  (str): InfluxDB measurement name in gaia_live.

    And implement:
        parse(raw) -> dict[str, Any] | None
    """

    sentence_id: str   # e.g. "GPGGA" or "*GGA"
    measurement: str   # e.g. "navigation"

    @abstractmethod
    def parse(self, raw: str) -> dict[str, Any] | None:
        """
        Parse a raw NMEA sentence string.

        Returns a dict of typed field values (float, int, str, bool) to be
        written as InfluxDB fields, or None if the sentence cannot be parsed.

        The raw string itself is always stored in gaia_raw by the engine,
        regardless of the return value here.
        """
        ...
