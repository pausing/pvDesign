"""IEC 60228 seed table (verify flag)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

SEED_DIR = Path(__file__).resolve().parent / "seed"


@lru_cache(maxsize=1)
def conductor_table() -> dict:
    path = SEED_DIR / "conductors_iec60228.json"
    return json.loads(path.read_text(encoding="utf-8"))


def alpha20(conductor: str) -> float:
    table = conductor_table()
    return float(table["alpha20_per_c"][conductor])


def r20_ohm_per_km(conductor: str, section_mm2: float, cls: int = 2, tinned: bool = False) -> Optional[float]:
    for row in conductor_table()["rows"]:
        if (
            row["conductor"] == conductor
            and abs(float(row["section_mm2"]) - section_mm2) < 1e-9
            and int(row["class"]) == cls
            and bool(row.get("tinned", False)) == tinned
        ):
            return float(row["r20_ohm_per_km"])
    return None


def is_standard_section(conductor: str, section_mm2: float, cls: int = 2) -> bool:
    for row in conductor_table()["rows"]:
        if row["conductor"] == conductor and int(row["class"]) == cls and abs(float(row["section_mm2"]) - section_mm2) < 1e-9:
            return True
    return False


def table_verified() -> bool:
    return False
