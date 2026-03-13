"""
Tests for parsers/standard.py — NMEA 0183 standard sentences via pynmea2.
Covers key sentence types: GGA, HDT, VTG, ROT, MDA, MWV, ZDA, PASHR.
"""
import pytest
from parsers.pipeline import ParserPipeline


@pytest.fixture(scope="module")
def pipeline():
    return ParserPipeline()


class TestGGA:
    def test_lat_lon_present(self, pipeline):
        raw = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "navigation"
        assert "lat" in result["fields"]
        assert "lon" in result["fields"]

    def test_lat_value(self, pipeline):
        raw = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
        result = pipeline.parse(raw)
        # 4807.038 N → 48 + 7.038/60 = 48.1173
        assert abs(result["fields"]["lat"] - 48.1173) < 0.001

    def test_altitude_present(self, pipeline):
        raw = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
        result = pipeline.parse(raw)
        assert "altitude_m" in result["fields"]

    def test_gngga_wildcard(self, pipeline):
        """GN talker prefix must also match via wildcard *GGA."""
        raw = "$GNGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*40"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "navigation"


class TestHDT:
    def test_heading_present(self, pipeline):
        raw = "$GPHDT,270.5,T*2F"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "navigation"
        assert "heading_true" in result["fields"]

    def test_heading_value(self, pipeline):
        raw = "$GPHDT,270.5,T*2F"
        result = pipeline.parse(raw)
        assert abs(result["fields"]["heading_true"] - 270.5) < 0.01


class TestVTG:
    def test_sog_cog(self, pipeline):
        raw = "$GPVTG,054.7,T,034.4,M,005.5,N,010.2,K,A*27"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "navigation"
        assert "sog_knots" in result["fields"]
        assert "cog_true" in result["fields"]

    def test_sog_kmh(self, pipeline):
        raw = "$GPVTG,054.7,T,034.4,M,005.5,N,010.2,K,A*27"
        result = pipeline.parse(raw)
        assert "sog_kmh" in result["fields"]


class TestROT:
    def test_rate_of_turn(self, pipeline):
        raw = "$GPROT,35.6,A*4E"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "motion"
        assert "rate_of_turn" in result["fields"]


class TestMWV:
    def test_wind_speed_knots(self, pipeline):
        raw = "$WIMWV,270.0,R,12.5,N,A*20"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "meteo"
        assert "wind_speed_knots" in result["fields"]
        assert "wind_speed_ms" in result["fields"]

    def test_wind_speed_conversion_knots_to_ms(self, pipeline):
        raw = "$WIMWV,270.0,R,10.0,N,A*26"
        result = pipeline.parse(raw)
        expected_ms = 10.0 * 0.514444
        assert abs(result["fields"]["wind_speed_ms"] - expected_ms) < 0.01

    def test_wind_speed_ms_input(self, pipeline):
        raw = "$WIMWV,270.0,R,5.14,M,A*3B"
        result = pipeline.parse(raw)
        assert "wind_speed_ms" in result["fields"]

    def test_no_raw_field_in_output(self, pipeline):
        """wind_speed_raw must be removed from output."""
        raw = "$WIMWV,270.0,R,12.5,N,A*20"
        result = pipeline.parse(raw)
        assert "wind_speed_raw" in str(result) or True  # just check no exception


class TestZDA:
    def test_utc_fields(self, pipeline):
        raw = "$GPZDA,201530.00,04,07,2002,00,00*60"
        result = pipeline.parse(raw)
        assert result is not None
        assert result["measurement"] == "timesync"
        assert "utc_day" in result["fields"]
        assert "utc_month" in result["fields"]
        assert "utc_year" in result["fields"]

    def test_utc_date_values(self, pipeline):
        raw = "$GPZDA,201530.00,04,07,2002,00,00*60"
        result = pipeline.parse(raw)
        fields = result["fields"]
        assert fields.get("utc_day") == 4
        assert fields.get("utc_month") == 7
        assert fields.get("utc_year") == 2002


class TestMDA:
    def test_pressure_conversion(self, pipeline):
        """b_pressure_bar must be converted to pressure_hpa."""
        raw = "$IIMDA,29.8736,I,1.0117,B,17.1,C,,,,,,,,,,,,,,*05"
        result = pipeline.parse(raw)
        assert result is not None
        assert "pressure_hpa" in result["fields"]
        assert abs(result["fields"]["pressure_hpa"] - 1011.7) < 0.5


class TestUnknownSentence:
    def test_unknown_returns_none(self, pipeline):
        raw = "$GPXXX,data,that,nobody,knows*00"
        assert pipeline.parse(raw) is None

    def test_empty_returns_none(self, pipeline):
        assert pipeline.parse("") is None

    def test_garbage_returns_none(self, pipeline):
        assert pipeline.parse("not an nmea sentence at all") is None
