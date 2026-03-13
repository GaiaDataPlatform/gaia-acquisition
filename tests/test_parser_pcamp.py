"""Tests for parsers/pcamp.py — Campbell Scientific weather station."""
import pytest
from parsers.pcamp import PcampParser


@pytest.fixture
def parser():
    return PcampParser()

# Real-format example (8 fields after PCAMP)
VALID = "$PCAMP,12.582,13.6413,1008.967,78.652,260.5461,605.9165,3.099071,1.752219*7A"
# Field with empty value (solar_rad absent)
EMPTY_FIELD = "$PCAMP,12.582,13.6413,1008.967,78.652,260.5461,,3.099071,1.752219"
# Too few fields
SHORT = "$PCAMP,12.582,13.6413*XX"
# Bad checksum
BAD_CS = "$PCAMP,12.582,13.6413,1008.967,78.652,260.5461,605.9165,3.099071,1.752219*FF"


class TestPcampMetadata:
    def test_sentence_id(self, parser):
        assert parser.sentence_id == "PCAMP"

    def test_measurement(self, parser):
        assert parser.measurement == "meteo"


class TestPcampValidSentence:
    def test_all_fields_present(self, parser):
        result = parser.parse(VALID)
        assert result is not None
        expected_fields = [
            "wind_speed_ms", "wind_speed_max_ms", "pressure_hpa",
            "rel_humidity", "wind_dir_true", "solar_radiation_wm2",
            "air_temp_c", "dew_point_c",
        ]
        for f in expected_fields:
            assert f in result, f"Missing field: {f}"

    def test_wind_speed_ms(self, parser):
        result = parser.parse(VALID)
        assert abs(result["wind_speed_ms"] - 12.582) < 0.001

    def test_pressure_hpa(self, parser):
        result = parser.parse(VALID)
        assert abs(result["pressure_hpa"] - 1008.967) < 0.001

    def test_air_temp(self, parser):
        result = parser.parse(VALID)
        assert abs(result["air_temp_c"] - 3.099071) < 0.001

    def test_derived_wind_speed_knots(self, parser):
        """wind_speed_knots must be derived from wind_speed_ms."""
        result = parser.parse(VALID)
        assert "wind_speed_knots" in result
        expected_knots = 12.582 / 0.514444
        assert abs(result["wind_speed_knots"] - expected_knots) < 0.01


class TestPcampEdgeCases:
    def test_empty_field_skipped(self, parser):
        result = parser.parse(EMPTY_FIELD)
        assert result is not None
        assert "solar_radiation_wm2" not in result

    def test_bad_checksum(self, parser):
        assert parser.parse(BAD_CS) is None

    def test_too_short(self, parser):
        assert parser.parse(SHORT) is None

    def test_returns_none_on_empty(self, parser):
        assert parser.parse("") is None


class TestPcampNonRaising:
    """Parser must never raise exceptions — always returns dict or None."""

    @pytest.mark.parametrize("raw", [
        "$PCAMP,,,,,,,*00",
        "$PCAMP,abc,def,ghi,jkl,mno,pqr,stu,vwx",
        "$PCAMP",
        "not nmea at all",
        "",
    ])
    def test_no_exception(self, parser, raw):
        result = parser.parse(raw)
        assert result is None or isinstance(result, dict)
