from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("PVDES_DATA_DIR", "/tmp/pvdes_test_data")
os.environ.setdefault("PV_BASE_PATH", "/pv")

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "mendizabal"


def expected_map() -> dict:
    raw = json.loads((FIXTURES / "expected_values.json").read_text(encoding="utf-8"))
    return {row["id"]: row for row in raw["expected"]}


def exp(eid: str):
    return expected_map()[eid]


def close(value, row, key=None):
    expected = row["expected"] if key is None else row["expected"][key]
    tol = row["tolerance"] if key is None else row["tolerance"][key]
    if tol is None:
        return True
    return abs(value - expected) <= tol


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    return TestClient(app)


@pytest.fixture
def fixtures_dir():
    return FIXTURES
