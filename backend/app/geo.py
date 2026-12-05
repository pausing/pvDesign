"""Georeferenced tracker helpers. Grid plants have empty geo_trackers and skip this path."""

from __future__ import annotations

import math
from typing import Optional

from app.models import GeoTracker, ItsPlacedItem, ItsPvBlock, ItsString

GEO_BOX_CLEAR_M = 8.0
GEO_OUTSET_M = 4.0
GEO_GRID_STEP_M = 8.0


def has_geo(block: ItsPvBlock) -> bool:
    return bool(block.geo_trackers)


def tracker_by_id(block: ItsPvBlock, tracker_id: Optional[str]) -> Optional[GeoTracker]:
    if not tracker_id:
        return None
    return next((t for t in block.geo_trackers if t.id == tracker_id), None)


def geo_axis_ends(tracker: GeoTracker) -> tuple[tuple[float, float], tuple[float, float]]:
    """Module ends along the tracker axis: centre ± length/2."""
    half = max(tracker.length_m, 0.0) / 2.0
    rad = math.radians(tracker.rotation_deg)
    dx = math.cos(rad) * half
    dy = math.sin(rad) * half
    return (tracker.x - dx, tracker.y - dy), (tracker.x + dx, tracker.y + dy)


def point_in_obb(
    px: float,
    py: float,
    tracker: GeoTracker,
    pad: float = 0.0,
) -> bool:
    rad = math.radians(tracker.rotation_deg)
    c, s = math.cos(rad), math.sin(rad)
    dx, dy = px - tracker.x, py - tracker.y
    lx = dx * c + dy * s
    ly = -dx * s + dy * c
    return abs(lx) <= tracker.length_m / 2.0 + pad and abs(ly) <= tracker.width_m / 2.0 + pad


def point_in_ring(px: float, py: float, ring: list[tuple[float, float]]) -> bool:
    if len(ring) < 3:
        return False
    inside = False
    j = len(ring) - 1
    for i, (xi, yi) in enumerate(ring):
        xj, yj = ring[j]
        if (yi > py) != (yj > py):
            xint = (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi
            if px < xint:
                inside = not inside
        j = i
    return inside


def geo_scale() -> tuple[float, float]:
    """World units are metres; Manhattan uses 1:1."""
    return 1.0, 1.0


def geo_asset_anchor(item: ItsPlacedItem) -> tuple[float, float]:
    """In geo mode (x, y) is the equipment position in metres (glyph centre)."""
    return item.x, item.y


def geo_bbox(block: ItsPvBlock) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for t in block.geo_trackers:
        hl, hw = t.length_m / 2.0, t.width_m / 2.0
        rad = math.radians(t.rotation_deg)
        c, s = math.cos(rad), math.sin(rad)
        for sx in (-hl, hl):
            for sy in (-hw, hw):
                xs.append(t.x + sx * c - sy * s)
                ys.append(t.y + sx * s + sy * c)
    for item in block.items:
        if item.kind == "table":
            continue
        xs.append(item.x)
        ys.append(item.y)
    if not xs:
        return 0.0, 0.0, 100.0, 100.0
    return min(xs), min(ys), max(xs), max(ys)


def strings_for_geo_tracker(tracker: GeoTracker) -> int:
    return max(1, int(tracker.strings or 1))


def string_id_for_geo(tracker_id: str, index: int) -> str:
    return f"{tracker_id}-s{index:03d}"


def host_for_string(block: ItsPvBlock, string: ItsString) -> Optional[GeoTracker]:
    return tracker_by_id(block, string.table_id)
