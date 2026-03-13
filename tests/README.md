# Tests — gaia-acquisition

## Setup

```bash
cd ingestor
pip install -r ../tests/requirements-dev.txt --break-system-packages
```

## Run unit tests

```bash
# From the project root
pytest tests/ -v

# Single module
pytest tests/test_parser_psxn.py -v

# Quick (skip pynmea2-dependent tests if not installed)
pytest tests/test_utils.py tests/test_parser_psxn.py tests/test_parser_pcamp.py tests/test_pipeline_dispatch.py -v
```

## Run smoke test (stack must be running)

```bash
# Local stack on default port (10110)
python3 tests/smoke_test.py

# Custom host and port, extended wait
python3 tests/smoke_test.py --host 192.168.4.X --port 10111 --wait 10

# Environment variables (automatically picks up the project .env)
INFLUXDB_ADMIN_TOKEN=mytoken python3 tests/smoke_test.py
```

## Adding tests for a new parser

Copy `TestParserTemplate` from `test_pipeline_dispatch.py` and adapt:

```python
class TestMyNewParser:
    SENTENCE_ID = "PMYNEW"
    MEASUREMENT = "my_measurement"

    @pytest.fixture
    def parser(self):
        from parsers.pmynew import PmynewParser
        return PmynewParser()

    def test_sentence_id(self, parser):
        assert parser.sentence_id == self.SENTENCE_ID

    # ... additional tests
```

## File reference

| File | Contents |
|------|----------|
| `conftest.py` | sys.path setup |
| `test_utils.py` | validate_checksum, nmea_lat/lon, safe_float/int |
| `test_parser_psxn.py` | $PSXN parser (Kongsberg Seapath) |
| `test_parser_pcamp.py` | $PCAMP parser (Campbell Scientific meteo) |
| `test_parser_pfbox.py` | $PFBOX parser (FerryBox — 60 fields) |
| `test_parser_pgbev_pgban.py` | $PGBEV / $PGBAN parsers (Gaia Blu proprietary) |
| `test_parser_standard.py` | Standard NMEA parser (pynmea2) |
| `test_pipeline_dispatch.py` | Dispatch pipeline + new parser template |
| `smoke_test.py` | End-to-end UDP → InfluxDB test |
