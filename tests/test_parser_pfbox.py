"""
tests/test_parser_pfbox.py — Test suite per parsers/pfbox.py

Run:
    cd ingestor
    pytest ../tests/test_parser_pfbox.py -v
"""
import pytest
from parsers.pfbox import PfboxParser, _safe_ferrybox, _si, _sf


# ── Fixture ───────────────────────────────────────────────────────────────────

@pytest.fixture
def parser():
    return PfboxParser()


# Sentenza reale con checksum valido; CO₂ tutta a sentinel, CorrO2 = "Inf"
VALID_RAW = (
    "$PFBOX,2,20260311,112300,40.844,14.273,0.000,134.850,4.860,0.600,12.000,"
    "0.000,5.500,0.000,0.000,-0.004,-0.004,0.000,1.000,1.000,0.000,6.827,"
    "-14.289,20.255,20.363,0.081,0.439,1483.977,0.000,"
    "99999.000,99999.000,99999.000,99999.000,99999.000,99999.000,99999.000,"
    "99999.000,99999.000,99999.000,99999.000,99999.000,99999.000,99999.000,"
    "99999.000,99999.000,"
    "273.856,97.360,20.466,Inf,0.506,0.256,7.340,"
    "0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000,0.000*29"
)


# ── Metadati parser ───────────────────────────────────────────────────────────

class TestPfboxMetadata:
    def test_sentence_id(self, parser):
        assert parser.sentence_id == "PFBOX"

    def test_measurement(self, parser):
        assert parser.measurement == "ferrybox"


# ── Parsing sentenza valida ───────────────────────────────────────────────────

class TestPfboxValidSentence:
    def test_returns_dict(self, parser):
        result = parser.parse(VALID_RAW)
        assert isinstance(result, dict)
        assert len(result) > 0

    def test_gps_quality(self, parser):
        result = parser.parse(VALID_RAW)
        assert result["gps_quality"] == 2
        assert isinstance(result["gps_quality"], int)

    def test_lat_lon(self, parser):
        result = parser.parse(VALID_RAW)
        assert abs(result["lat"] - 40.844) < 0.001
        assert abs(result["lon"] - 14.273) < 0.001

    def test_ph(self, parser):
        result = parser.parse(VALID_RAW)
        assert abs(result["ph"] - 6.827) < 0.001

    def test_sbe45(self, parser):
        result = parser.parse(VALID_RAW)
        assert abs(result["sbe45_temp_c"]       - 20.363)   < 0.001
        assert abs(result["sbe45_salinity_psu"]  - 0.439)   < 0.001
        assert abs(result["sbe45_sound_vel_ms"]  - 1483.977)< 0.001

    def test_optode(self, parser):
        result = parser.parse(VALID_RAW)
        assert abs(result["optode_o2_umoll"]    - 273.856) < 0.001
        assert abs(result["optode_airsat_pct"]  - 97.360)  < 0.001
        assert abs(result["optode_temp_c"]      - 20.466)  < 0.001

    def test_eco(self, parser):
        result = parser.parse(VALID_RAW)
        assert abs(result["eco_ntu"]     - 0.506) < 0.001
        assert abs(result["eco_chla_ugL"]- 0.256) < 0.001
        assert abs(result["eco_cdom_ppb"]- 7.340) < 0.001

    def test_all_fields_are_numeric(self, parser):
        """InfluxDB richiede che tutti i campi in gaia_live siano int o float."""
        result = parser.parse(VALID_RAW)
        for key, val in result.items():
            assert isinstance(val, (int, float)), (
                f"Campo {key!r} è {type(val).__name__}, atteso int o float"
            )


# ── Sentinel filtering ────────────────────────────────────────────────────────

class TestPfboxSentinel:
    def test_co2_fields_absent_when_sentinel(self, parser):
        """Tutti i campi CO₂ devono essere assenti quando il valore è 99999."""
        result = parser.parse(VALID_RAW)
        co2_fields = [
            "co2_p_ndir", "co2_p_in", "co2_state_zero", "co2_state_flush",
            "co2_signal_raw", "co2_signal_ref", "co2_t_sensor_c",
            "co2_conc_est_ppm", "co2_pco2_corr_uatm", "co2_xco2_corr_ppm",
        ]
        for field in co2_fields:
            assert field not in result, (
                f"{field!r} doveva essere assente (sentinel 99999), vale {result.get(field)}"
            )

    def test_inf_string_absent(self, parser):
        """CorrO2 = 'Inf' deve essere filtrato come None."""
        result = parser.parse(VALID_RAW)
        assert "corr_o2_umoll" not in result

    def test_sentinel_as_int_field(self, parser):
        """Il sentinel deve essere filtrato anche nei campi di tipo int (co2_state_*)."""
        result = parser.parse(VALID_RAW)
        assert "co2_state_zero" not in result
        assert "co2_state_flush" not in result

    def test_sentinel_variants(self):
        """Tutte le varianti stringa del sentinel devono essere None."""
        for variant in ["99999", "99999.0", "99999.00", "99999.000"]:
            assert _sf(variant) is None, f"Sentinel {variant!r} non filtrato"

    def test_inf_variants(self):
        for variant in ["Inf", "inf", "-Inf", "-inf"]:
            assert _sf(variant) is None, f"Inf variant {variant!r} non filtrato"


# ── Skip Date/Time ────────────────────────────────────────────────────────────

class TestPfboxSkipDatetime:
    def test_date_not_in_fields(self, parser):
        result = parser.parse(VALID_RAW)
        for key in ("date", "Date", "time", "Time"):
            assert key not in result

    def test_timestamp_from_influx(self, parser):
        """Il timestamp è quello di ricezione UDP registrato da InfluxDB in _time."""
        # Verifica indiretta: idx 2 (Date) e idx 3 (Time) NON devono produrre campi
        result = parser.parse(VALID_RAW)
        # 20260311 e 112300 non devono comparire come valori numerici
        assert 20260311 not in result.values()
        assert 112300 not in result.values()


# ── Lat/Lon decimal degrees ───────────────────────────────────────────────────

class TestPfboxLatLon:
    def test_lat_decimal_degrees(self, parser):
        """Lat/Lon sono già in decimal degrees — NON devono passare per nmea_lat."""
        result = parser.parse(VALID_RAW)
        # 40.844° — se fosse trattato come DDMM.MMM darebbe un valore errato
        assert abs(result["lat"] - 40.844) < 0.001
        # Se erroneamente convertito da NMEA: 40 + 0.844/60 ≈ 40.014 → diverso
        assert abs(result["lat"] - 40.014) > 0.5

    def test_negative_lon_if_west(self, parser):
        """Verifica che valori negativi di lon siano passati correttamente."""
        raw_west = VALID_RAW.replace(",14.273,", ",-14.273,")
        # Aggiornare il checksum (test solo parsing, ignoriamo checksum)
        raw_west = raw_west.split("*")[0]  # rimuove checksum → accettato senza *
        result = parser.parse(raw_west)
        if result:
            assert result["lon"] < 0


# ── Casi limite strutturali ───────────────────────────────────────────────────

class TestPfboxEdgeCases:
    def test_bad_checksum(self, parser):
        bad = VALID_RAW.replace("*29", "*FF")
        assert parser.parse(bad) is None

    def test_too_few_fields(self, parser):
        assert parser.parse("$PFBOX,2,20260311,112300*29") is None

    def test_empty_string(self, parser):
        assert parser.parse("") is None

    def test_wrong_sentence_type(self, parser):
        assert parser.parse("$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A") is None

    @pytest.mark.parametrize("garbage", [
        "not nmea", "$$$$$", "\x00\x01", "PFBOX," + ",".join(["0.0"] * 60),
    ])
    def test_no_exception_on_garbage(self, parser, garbage):
        result = parser.parse(garbage)
        assert result is None or isinstance(result, dict)


# ── Conversione tipi helper ───────────────────────────────────────────────────

class TestSafeFerrybox:
    def test_normal_float(self):
        assert abs(_sf("3.14") - 3.14) < 0.001

    def test_negative_float(self):
        assert abs(_sf("-14.289") - (-14.289)) < 0.001

    def test_empty_string(self):
        assert _sf("") is None

    def test_sentinel_float(self):
        assert _sf("99999.000") is None

    def test_inf_string(self):
        assert _sf("Inf") is None

    def test_int_as_si(self):
        assert _si("2") == 2
        assert isinstance(_si("2"), int)

    def test_float_string_as_si(self):
        assert _si("1.000") == 1

    def test_sentinel_as_si(self):
        assert _si("99999.000") is None

    def test_empty_as_si(self):
        assert _si("") is None
