"""Tests for parsers/psxn.py — Kongsberg Seapath PSXN sentences."""
import pytest
from parsers.psxn import PsxnParser


@pytest.fixture
def parser():
    return PsxnParser()


class TestPsxnSubtype23:
    """$PSXN,23 — attitude output: roll, pitch, heading, heave"""

    VALID = "$PSXN,23,-1.234,2.567,270.891,-0.045*XX"
    # Recompute checksum for a truly valid sentence
    VALID_CS = "$PSXN,23,-0.50,1.20,270.10,-0.03*39"

    def test_sentence_id(self, parser):
        assert parser.sentence_id == "PSXN"

    def test_measurement(self, parser):
        assert parser.measurement == "motion"

    def test_valid_fields_present(self, parser):
        # Disable checksum validation by passing a sentence without *
        raw = "$PSXN,23,-0.50,1.20,270.10,-0.03"
        # No checksum → validate_checksum returns True
        result = parser.parse(raw)
        assert result is not None
        assert "roll" in result
        assert "pitch" in result
        assert "heading_true" in result
        assert "heave" in result

    def test_roll_value(self, parser):
        raw = "$PSXN,23,-0.50,1.20,270.10,-0.03"
        result = parser.parse(raw)
        assert result is not None
        assert abs(result["roll"] - (-0.50)) < 0.001

    def test_pitch_value(self, parser):
        raw = "$PSXN,23,-0.50,1.20,270.10,-0.03"
        result = parser.parse(raw)
        assert abs(result["pitch"] - 1.20) < 0.001

    def test_heading_value(self, parser):
        raw = "$PSXN,23,-0.50,1.20,270.10,-0.03"
        result = parser.parse(raw)
        assert abs(result["heading_true"] - 270.10) < 0.001

    def test_heave_value(self, parser):
        raw = "$PSXN,23,-0.50,1.20,270.10,-0.03"
        result = parser.parse(raw)
        assert abs(result["heave"] - (-0.03)) < 0.001

    def test_too_short(self, parser):
        assert parser.parse("$PSXN,23,-0.50,1.20") is None

    def test_bad_checksum(self, parser):
        assert parser.parse("$PSXN,23,-0.50,1.20,270.10,-0.03*FF") is None


class TestPsxnSubtype24:
    """$PSXN,24 — sensor velocity: vx, vy, vz"""

    def test_valid(self, parser):
        raw = "$PSXN,24,0.12,-0.05,0.01"
        result = parser.parse(raw)
        assert result is not None
        assert "vel_x" in result
        assert "vel_y" in result
        assert "vel_z" in result

    def test_velocity_values(self, parser):
        raw = "$PSXN,24,0.12,-0.05,0.01"
        result = parser.parse(raw)
        assert abs(result["vel_x"] - 0.12) < 0.001
        assert abs(result["vel_y"] - (-0.05)) < 0.001
        assert abs(result["vel_z"] - 0.01) < 0.001

    def test_too_short(self, parser):
        assert parser.parse("$PSXN,24,0.12") is None


class TestPsxnUnhandledSubtypes:
    """Subtypes 20 (status) and 26 (lever arm) return None — raw stored only."""

    def test_subtype_20(self, parser):
        assert parser.parse("$PSXN,20,some,status,data") is None

    def test_subtype_26(self, parser):
        assert parser.parse("$PSXN,26,label,1.0,2.0,3.0") is None

    def test_unknown_subtype(self, parser):
        assert parser.parse("$PSXN,99,whatever") is None

    def test_missing_subtype(self, parser):
        assert parser.parse("$PSXN") is None
