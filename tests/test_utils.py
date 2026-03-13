"""Tests for parsers/utils.py — checksum validation and coordinate conversion."""
import pytest
from parsers.utils import validate_checksum, nmea_lat, nmea_lon, safe_float, safe_int


class TestValidateChecksum:
    def test_valid_checksum(self):
        # Known-good sentences
        assert validate_checksum("$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47")
        assert validate_checksum("$PSXN,23,-0.5,1.2,270.1,-0.03*6A")

    def test_invalid_checksum(self):
        assert not validate_checksum("$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*FF")

    def test_no_checksum_accepted(self):
        # Sentences without * are accepted as-is
        assert validate_checksum("$GPGGA,123519,4807.038,N,01131.000,E,1")

    def test_empty_string(self):
        assert validate_checksum("")  # no checksum = accepted

    def test_malformed_checksum(self):
        assert not validate_checksum("$GPGGA,data*XZ")  # non-hex chars


class TestNmeaLat:
    def test_north(self):
        result = nmea_lat("4421.4369", "N")
        assert result is not None
        assert abs(result - 44.357282) < 0.000001

    def test_south(self):
        result = nmea_lat("4421.4369", "S")
        assert result is not None
        assert result < 0
        assert abs(result - (-44.357282)) < 0.000001

    def test_empty_inputs(self):
        assert nmea_lat("", "N") is None
        assert nmea_lat("4421.4369", "") is None

    def test_invalid(self):
        assert nmea_lat("ABCD", "N") is None


class TestNmeaLon:
    def test_east(self):
        result = nmea_lon("01229.3754", "E")
        assert result is not None
        assert abs(result - 12.489590) < 0.000001

    def test_west(self):
        result = nmea_lon("01229.3754", "W")
        assert result is not None
        assert result < 0


class TestSafeFloat:
    def test_valid(self):
        assert safe_float("3.14") == pytest.approx(3.14)

    def test_empty(self):
        assert safe_float("") is None
        assert safe_float("   ") is None

    def test_invalid(self):
        assert safe_float("abc") is None

    def test_negative(self):
        assert safe_float("-1.5") == pytest.approx(-1.5)


class TestSafeInt:
    def test_valid(self):
        assert safe_int("42") == 42

    def test_empty(self):
        assert safe_int("") is None

    def test_float_string(self):
        assert safe_int("3.14") is None

    def test_negative(self):
        assert safe_int("-7") == -7
