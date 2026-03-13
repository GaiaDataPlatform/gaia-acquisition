"""
Tests for $PGBEV (pgbev.py) and $PGBAN (pgban.py) — Gaia Blu proprietary parsers.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "ingestor"))

import pytest
from parsers.pgbev import PgbevParser
from parsers.pgban import PgbanParser


# ── PGBEV ──────────────────────────────────────────────────────────────────

class TestPgbevParserBasic:
    def setup_method(self):
        self.p = PgbevParser()

    def test_sentence_id(self):
        assert self.p.sentence_id == "PGBEV"

    def test_measurement(self):
        assert self.p.measurement == "event"

    def test_nominal(self):
        raw = "$PGBEV,2026-02-12 11:25:34,EMSO26SA,CTD,CAST,START,r.demarco*5A"
        r = self.p.parse(raw)
        assert r is not None
        assert r["cruise"]     == "EMSO26SA"
        assert r["type"]       == "CTD"
        assert r["task"]       == "CAST"
        assert r["event"]      == "START"
        assert r["operator"]   == "r.demarco"
        assert r["event_time"] == "2026-02-12 11:25:34"

    def test_end_event(self):
        raw = "$PGBEV,2026-02-12 13:10:00,EMSO26SA,CTD,CAST,END,r.demarco*56"
        r = self.p.parse(raw)
        assert r is not None
        assert r["event"] == "END"

    def test_abort_event(self):
        raw = "$PGBEV,2026-02-12 14:00:00,EMSO26SA,ROV,DIVE,ABORT,t.bianchi*45"
        r = self.p.parse(raw)
        assert r is not None
        assert r["event"] == "ABORT"

    def test_no_checksum_accepted(self):
        """Sentenze senza checksum sono accettate (uso interno)."""
        raw = "$PGBEV,2026-02-12 11:25:34,EMSO26SA,CTD,CAST,START,r.demarco"
        r = self.p.parse(raw)
        assert r is not None

    def test_bad_checksum_rejected(self):
        raw = "$PGBEV,2026-02-12 11:25:34,EMSO26SA,CTD,CAST,START,r.demarco*FF"
        r = self.p.parse(raw)
        assert r is None

    def test_too_few_fields(self):
        raw = "$PGBEV,2026-02-12 11:25:34,EMSO26SA,CTD"
        r = self.p.parse(raw)
        assert r is None

    def test_different_types(self):
        for t in ("MULTIBEAM", "ADCP", "FERRYBOX", "SURVEY"):
            raw = f"$PGBEV,2026-02-12 10:00:00,TEST,{t},RUN,START,op"
            r = self.p.parse(raw)
            assert r is not None and r["type"] == t


class TestPgbevParserEdgeCases:
    def setup_method(self):
        self.p = PgbevParser()

    def test_spaces_stripped(self):
        raw = "$PGBEV, 2026-02-12 11:25:34 , EMSO26SA , CTD , CAST , START , r.demarco *00"
        r = self.p.parse(raw)
        # Spaces around delimiter tokens are stripped
        assert r is not None

    def test_multibeam_survey(self):
        raw = "$PGBEV,2026-03-01 08:00:00,WOMBlue2026,MULTIBEAM,TRANSECT,START,navigator*72"
        r = self.p.parse(raw)
        assert r is not None
        assert r["cruise"] == "WOMBlue2026"
        assert r["task"]   == "TRANSECT"


# ── PGBAN ──────────────────────────────────────────────────────────────────

class TestPgbanParserBasic:
    def setup_method(self):
        self.p = PgbanParser()

    def test_sentence_id(self):
        assert self.p.sentence_id == "PGBAN"

    def test_measurement(self):
        assert self.p.measurement == "annotation"

    def test_nominal_warning(self):
        raw = "$PGBAN,2026-02-12 11:25:34,WARNING,Ferrybox: low level of reagents,FerryBox*3B"
        r = self.p.parse(raw)
        assert r is not None
        assert r["level"]           == "WARNING"
        assert r["operator"]        == "FerryBox"
        assert r["annotation_time"] == "2026-02-12 11:25:34"
        assert "Ferrybox" in r["description"]

    def test_description_with_internal_comma(self):
        """Virgola interna alla descrizione deve essere preservata."""
        raw = "$PGBAN,2026-02-12 11:25:34,WARNING,Ferrybox: low level of reagents, please check,FerryBox*7F"
        r = self.p.parse(raw)
        assert r is not None
        assert "," in r["description"]
        assert "please check" in r["description"]

    def test_info_level(self):
        raw = "$PGBAN,2026-02-12 11:27:00,INFO,CTD cast 12 started at 40.84N 14.27E,r.demarco*7B"
        r = self.p.parse(raw)
        assert r is not None
        assert r["level"] == "INFO"

    def test_error_level(self):
        raw = "$PGBAN,2026-02-12 15:00:00,ERROR,ADCP communication timeout,system*29"
        r = self.p.parse(raw)
        assert r is not None
        assert r["level"] == "ERROR"

    def test_custom_level_preserved(self):
        """Livelli non standard vengono preservati così come sono."""
        raw = "$PGBAN,2026-02-12 15:00:00,MAINTENANCE,Changing reagents cartridge,operator*63"
        r = self.p.parse(raw)
        assert r is not None
        assert r["level"] == "MAINTENANCE"

    def test_no_checksum_accepted(self):
        raw = "$PGBAN,2026-02-12 11:25:34,NOTE,Manual observation: visibility 5nm,r.demarco"
        r = self.p.parse(raw)
        assert r is not None

    def test_bad_checksum_rejected(self):
        raw = "$PGBAN,2026-02-12 11:25:34,WARNING,Some message,operator*FF"
        r = self.p.parse(raw)
        assert r is None

    def test_too_few_fields(self):
        raw = "$PGBAN,2026-02-12 11:25:34,WARNING"
        r = self.p.parse(raw)
        assert r is None


class TestPgbanParserEdgeCases:
    def setup_method(self):
        self.p = PgbanParser()

    def test_level_normalised_to_upper(self):
        raw = "$PGBAN,2026-02-12 12:00:00,warning,Test message,op*76"
        r = self.p.parse(raw)
        # "warning" is a known level → normalised to upper
        assert r is not None
        assert r["level"] == "WARNING"

    def test_ferrybox_reagents_exact(self):
        """Replica dell'esempio dal documento di specifica."""
        raw = "$PGBAN,2026-02-12 11:25:34,WARNING,Ferrybox: low level of reagents, FerryBox*1B"
        r = self.p.parse(raw)
        assert r is not None
        assert r["level"]    == "WARNING"
        assert r["operator"] == "FerryBox"

    def test_gaia_metadata_annotation(self):
        raw = "$PGBAN,2026-03-11 09:00:00,INFO,Mission WOMBlue2026 leg 3 started,gaia-metadata*00"
        r = self.p.parse(raw)
        assert r is not None
        assert r["operator"] == "gaia-metadata"
