"""Global price libraries under PVDES_DATA_DIR/price_libraries."""

from __future__ import annotations

import json
from pathlib import Path
from threading import Lock
from typing import Optional
from uuid import uuid4

from app.dc_study.models import PriceItem, PriceLibrary
from app.seed import utc_now
from app import storage

_lock = Lock()
_SEEDED = False


def _root() -> Path:
    path = storage.DATA_DIR / "price_libraries"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _index_path() -> Path:
    return _root() / "index.json"


def _lib_path(lid: str) -> Path:
    return _root() / f"{lid}.json"


def _read_index() -> list[dict]:
    p = _index_path()
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


def _write_index(items: list[dict]) -> None:
    _index_path().write_text(json.dumps(items, indent=2), encoding="utf-8")


def _summary(lib: PriceLibrary) -> dict:
    return {
        "id": lib.id,
        "name": lib.name,
        "region_default": lib.region_default,
        "currency": lib.currency,
        "n_items": len(lib.items),
        "updated_at": lib.updated_at,
    }


def seed_default_library() -> None:
    global _SEEDED
    here = Path(__file__).resolve().parent
    fixture = here / "seed" / "price_library.json"
    if not fixture.exists():
        fixture = (
            Path(__file__).resolve().parents[2]
            / "tests"
            / "dc_study"
            / "fixtures"
            / "mendizabal"
            / "price_library.json"
        )
    with _lock:
        if _SEEDED:
            return
        _root()
        items = _read_index()
        if any(i.get("id") == "men-costos-ref" for i in items) or _lib_path("men-costos-ref").exists():
            _SEEDED = True
            return
        if not fixture.exists():
            _SEEDED = True
            return
        raw = json.loads(fixture.read_text(encoding="utf-8"))
        blob = raw.get("price_library", raw)
        blob.setdefault("id", "men-costos-ref")
        blob.setdefault("created_at", utc_now())
        blob.setdefault("updated_at", utc_now())
        lib = PriceLibrary.model_validate(blob)
        _lib_path(lib.id).write_text(lib.model_dump_json(indent=2), encoding="utf-8")
        _write_index([_summary(lib)])
        _SEEDED = True


def list_libraries() -> list[dict]:
    seed_default_library()
    with _lock:
        return _read_index()


def get_library(lid: str) -> Optional[PriceLibrary]:
    seed_default_library()
    path = _lib_path(lid)
    if not path.exists():
        return None
    return PriceLibrary.model_validate(json.loads(path.read_text(encoding="utf-8")))


def save_library(lib: PriceLibrary) -> PriceLibrary:
    seed_default_library()
    lib.updated_at = utc_now()
    if not lib.created_at:
        lib.created_at = lib.updated_at
    with _lock:
        _lib_path(lib.id).write_text(lib.model_dump_json(indent=2), encoding="utf-8")
        items = [i for i in _read_index() if i.get("id") != lib.id]
        items.append(_summary(lib))
        _write_index(items)
    return lib


def create_library(name: str, region: str = "MX", currency: str = "USD") -> PriceLibrary:
    lib = PriceLibrary(id=str(uuid4()), name=name, region_default=region, currency=currency, created_at=utc_now())  # type: ignore[arg-type]
    return save_library(lib)


def delete_library(lid: str) -> bool:
    path = _lib_path(lid)
    if not path.exists():
        return False
    with _lock:
        path.unlink(missing_ok=True)
        items = [i for i in _read_index() if i.get("id") != lid]
        _write_index(items)
    return True


def snapshot_items(lid: str) -> list[PriceItem]:
    lib = get_library(lid)
    if lib is None:
        return []
    return list(lib.items)
