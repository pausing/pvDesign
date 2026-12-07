"""Grid magnet and snap-to-asset math for the ITS Placement canvas.

Coordinates are local metres (DXF / geo) or the same space the caller already uses.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional, Sequence


def default_placement_settings() -> dict:
    return {
        "magnet": True,
        "show_grid": True,
        "step_x": 1.0,
        "step_y": 1.0,
        "origin_x": 0.0,
        "origin_y": 0.0,
        "rotation_deg": 0.0,
        "snap_to_asset": False,
    }


def _step(value: float, fallback: float = 1.0) -> float:
    return fallback if value is None or abs(value) < 1e-9 else float(value)


def world_to_grid(x: float, y: float, origin_x: float, origin_y: float, rotation_deg: float) -> tuple[float, float]:
    rad = math.radians(rotation_deg)
    dx, dy = x - origin_x, y - origin_y
    c, s = math.cos(rad), math.sin(rad)
    return dx * c + dy * s, -dx * s + dy * c


def grid_to_world(gx: float, gy: float, origin_x: float, origin_y: float, rotation_deg: float) -> tuple[float, float]:
    rad = math.radians(rotation_deg)
    c, s = math.cos(rad), math.sin(rad)
    return origin_x + gx * c - gy * s, origin_y + gx * s + gy * c


def snap_to_grid(
    x: float,
    y: float,
    *,
    step_x: float = 1.0,
    step_y: float = 1.0,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    rotation_deg: float = 0.0,
    enabled: bool = True,
) -> tuple[float, float]:
    if not enabled:
        return x, y
    sx, sy = _step(step_x), _step(step_y)
    gx, gy = world_to_grid(x, y, origin_x, origin_y, rotation_deg)
    gx = round(gx / sx) * sx
    gy = round(gy / sy) * sy
    return grid_to_world(gx, gy, origin_x, origin_y, rotation_deg)


def _asset_anchors(cx: float, cy: float, length: float, width: float, rotation_deg: float) -> list[tuple[float, float]]:
    """Centres plus edge midpoints of the oriented rectangle."""
    hl, hw = max(length, 0.0) / 2.0, max(width, 0.0) / 2.0
    rad = math.radians(rotation_deg)
    c, s = math.cos(rad), math.sin(rad)
    local = [(0.0, 0.0), (hl, 0.0), (-hl, 0.0), (0.0, hw), (0.0, -hw)]
    out: list[tuple[float, float]] = []
    for lx, ly in local:
        out.append((cx + lx * c - ly * s, cy + lx * s + ly * c))
    return out


def snap_to_assets(
    x: float,
    y: float,
    others: Sequence[tuple[float, float, float, float, float]],
    *,
    threshold: float = 1.0,
) -> tuple[float, float]:
    """Snap (x, y) to the nearest centre/edge of other assets within threshold metres.

    Each other asset is (cx, cy, length_m, width_m, rotation_deg).
    """
    best = None
    best_d = threshold
    for cx, cy, length, width, rot in others:
        for ax, ay in _asset_anchors(cx, cy, length, width, rot):
            d = math.hypot(x - ax, y - ay)
            if d <= best_d:
                best_d = d
                best = (ax, ay)
    return best if best is not None else (x, y)


def snap_point(
    x: float,
    y: float,
    settings: Optional[dict] = None,
    *,
    others: Iterable[tuple[float, float, float, float, float]] = (),
) -> tuple[float, float]:
    cfg = {**default_placement_settings(), **(settings or {})}
    nx, ny = x, y
    if cfg.get("magnet"):
        nx, ny = snap_to_grid(
            nx,
            ny,
            step_x=float(cfg["step_x"]),
            step_y=float(cfg["step_y"]),
            origin_x=float(cfg["origin_x"]),
            origin_y=float(cfg["origin_y"]),
            rotation_deg=float(cfg["rotation_deg"]),
            enabled=True,
        )
    if cfg.get("snap_to_asset"):
        thresh = min(float(cfg["step_x"]) or 1.0, float(cfg["step_y"]) or 1.0, 2.0)
        nx, ny = snap_to_assets(nx, ny, list(others), threshold=max(thresh, 0.25))
    return nx, ny


def nudge_delta(
    dx_steps: int,
    dy_steps: int,
    settings: Optional[dict] = None,
    *,
    shift: bool = False,
) -> tuple[float, float]:
    """World-space translation for arrow-key nudge (one grid step, Shift = 10)."""
    cfg = {**default_placement_settings(), **(settings or {})}
    mul = 10 if shift else 1
    sx, sy = _step(float(cfg["step_x"])), _step(float(cfg["step_y"]))
    gx, gy = sx * dx_steps * mul, sy * dy_steps * mul
    x0, y0 = grid_to_world(0.0, 0.0, float(cfg["origin_x"]), float(cfg["origin_y"]), float(cfg["rotation_deg"]))
    x1, y1 = grid_to_world(gx, gy, float(cfg["origin_x"]), float(cfg["origin_y"]), float(cfg["rotation_deg"]))
    return x1 - x0, y1 - y0
