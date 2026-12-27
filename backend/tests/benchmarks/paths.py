"""Shared locations for benchmark inputs and saved runs."""
from pathlib import Path

BENCHMARKS = Path(__file__).resolve().parent
FIXTURES = BENCHMARKS.parent / "fixtures"
EXTRACTION_RESULTS = BENCHMARKS / "extraction" / "results"
