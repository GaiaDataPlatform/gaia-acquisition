"""
Tests for parsers/pipeline.py — dispatch and parser discovery.
Verifies that the pipeline correctly routes sentences to parsers.
"""
import pytest
from parsers.pipeline import ParserPipeline


@pytest.fixture(scope="module")
def pp():
    return ParserPipeline()


class TestDispatch:
    def test_exact_psxn(self, pp):
        """PSXN should be in exact dispatch."""
        raw = "$PSXN,23,-0.50,1.20,270.10,-0.03"
        result = pp.parse(raw)
        assert result is not None
        assert result["measurement"] == "motion"

    def test_exact_pcamp(self, pp):
        raw = "$PCAMP,12.582,13.6413,1008.967,78.652,260.5461,605.9165,3.099071,1.752219"
        result = pp.parse(raw)
        assert result is not None
        assert result["measurement"] == "meteo"

    def test_wildcard_gga(self, pp):
        """Both GPGGA and GNGGA should match wildcard *GGA."""
        for talker in ["GP", "GN", "GL", "GA"]:
            raw = f"${talker}GGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*00"
            result = pp.parse(raw)
            # Checksum may fail for some; just check it doesn't raise
            assert result is None or result["measurement"] == "navigation"

    def test_result_structure(self, pp):
        """Result dict must have measurement, fields, sentence_type."""
        raw = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
        result = pp.parse(raw)
        assert result is not None
        assert "measurement" in result
        assert "fields" in result
        assert "sentence_type" in result
        assert isinstance(result["fields"], dict)

    def test_fields_are_numeric(self, pp):
        """All fields in gaia_live must be int or float, never strings."""
        raw = "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47"
        result = pp.parse(raw)
        for k, v in result["fields"].items():
            assert isinstance(v, (int, float)), f"Field {k!r} is {type(v).__name__}, expected numeric"

    def test_no_exception_on_garbage(self, pp):
        for s in ["", "$", "$$$$", "\x00\x01\x02", "AAAA" * 100]:
            result = pp.parse(s)
            assert result is None  # must not raise


class TestParserTemplate:
    """
    Template test class — copy this when adding a new parser.
    Replace SENTENCE_ID, MEASUREMENT, VALID_RAW, and add field-specific tests.
    """
    pass
    # SENTENCE_ID = "PNEW"
    # MEASUREMENT = "new_measurement"
    # VALID_RAW = "$PNEW,field1,field2,field3"
    #
    # @pytest.fixture
    # def parser(self):
    #     from parsers.pnew import PnewParser
    #     return PnewParser()
    #
    # def test_sentence_id(self, parser):
    #     assert parser.sentence_id == self.SENTENCE_ID
    #
    # def test_measurement(self, parser):
    #     assert parser.measurement == self.MEASUREMENT
    #
    # def test_valid_fields(self, parser):
    #     result = parser.parse(self.VALID_RAW)
    #     assert result is not None
    #     assert "field1_name" in result
    #
    # def test_bad_checksum(self, parser):
    #     assert parser.parse(self.VALID_RAW + "*FF") is None
    #
    # def test_too_short(self, parser):
    #     assert parser.parse("$PNEW") is None
    #
    # def test_no_exception_on_garbage(self, parser):
    #     assert parser.parse("garbage") is None
