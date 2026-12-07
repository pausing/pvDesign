from __future__ import annotations

import json
from pathlib import Path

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
