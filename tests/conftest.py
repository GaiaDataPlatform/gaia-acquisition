"""
Pytest configuration and shared fixtures for gaia-acquisition tests.

Run from the project root:
    cd ingestor
    pip install pytest --break-system-packages
    pytest ../tests/ -v
"""
import sys
from pathlib import Path

# Make ingestor/ importable
sys.path.insert(0, str(Path(__file__).parent.parent / "ingestor"))
