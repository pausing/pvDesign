"""Tracker axis convention: rotation 0 = north-south, degrees clockwise from north.

DXF / AutoCAD angles are 0 = east, counter-clockwise. Convert on import.
Legacy plants stored the AutoCAD-style angle; ``ensure_north_cw_convention``
rotates stored values once (idempotent via ``rotation_north_cw``).
"""

from __future__ import annotations

import math
from typing import Optional

from app.models import GeoTracker, ItsPvBlock, ItsWarning, TrackerPose

DEFAULT_NS_TOLERANCE_DEG = 5.0


def acad_to_north_cw(acad_deg: float) -> float:
    """AutoCAD 0=east CCW → app 0=north, clockwise from north."""
    return (90.0 - float(acad_deg)) % 360.0


def north_cw_to_acad(app_deg: float) -> float:
    return (90.0 - float(app_deg)) % 360.0


def axis_unit(rotation_deg: float, *, y_up: bool = True) -> tuple[float, float]:
    """Unit vector along the tracker long axis (rotation 0 → north)."""
    rad = math.radians(rotation_deg)
    dx = math.sin(rad)
    dy = math.cos(rad) if y_up else -math.cos(rad)
    return dx, dy


def width_unit(rotation_deg: float, *, y_up: bool = True) -> tuple[float, float]:
    """Unit vector along tracker width; rotation 0 → east."""
    ux, uy = axis_unit(rotation_deg, y_up=y_up)
    # 90° clockwise from the axis in the same Y convention.
    if y_up:
        return uy, -ux
    return -uy, ux


def ns_deviation_deg(rotation_deg: float) -> float:
    """Smallest angle between the tracker axis and north-south (0 or 180)."""
    a = abs(float(rotation_deg)) % 180.0
    return min(a, 180.0 - a)


def is_ns_axis(rotation_deg: float, tolerance_deg: float = DEFAULT_NS_TOLERANCE_DEG) -> bool:
    return ns_deviation_deg(rotation_deg) <= tolerance_deg + 1e-9


def _migrate_angle(old_acad: float) -> float:
    return acad_to_north_cw(old_acad)


def ensure_north_cw_convention(block: ItsPvBlock) -> ItsPvBlock:
    """Idempotent: convert stored AutoCAD-style angles once, then set the flag."""
    if block.rotation_north_cw:
        return block
    geos = [
        g.model_copy(update={"rotation_deg": _migrate_angle(g.rotation_deg)})
        for g in block.geo_trackers or []
    ]
    poses = {
        k: v.model_copy(update={"rotation_deg": _migrate_angle(v.rotation_deg)})
        for k, v in (block.tracker_poses or {}).items()
    }
    return block.model_copy(
        update={
            "geo_trackers": geos,
            "tracker_poses": poses,
            "rotation_north_cw": True,
        }
    )


def ns_tolerance_of(block: ItsPvBlock) -> float:
    settings = block.placement_settings
    if settings is None or settings.ns_tolerance_deg is None:
        return DEFAULT_NS_TOLERANCE_DEG
    return max(0.0, float(settings.ns_tolerance_deg))


def ns_axis_warnings(block: ItsPvBlock, tolerance_deg: Optional[float] = None) -> list[ItsWarning]:
    tol = ns_tolerance_of(block) if tolerance_deg is None else tolerance_deg
    out: list[ItsWarning] = []
    for g in block.geo_trackers or []:
        dev = ns_deviation_deg(g.rotation_deg)
        if dev > tol:
            out.append(
                ItsWarning(
                    code="tracker_not_ns",
                    level="warn",
                    message=(
                        f"Tracker {g.type or g.id} axis is {dev:.1f}° from N-S "
                        f"(tolerance {tol:g}°). Rotation 0 = N-S, clockwise from north."
                    ),
                    asset_id=g.id,
                )
            )
    for kid, pose in (block.tracker_poses or {}).items():
        dev = ns_deviation_deg(pose.rotation_deg)
        if dev > tol:
            out.append(
                ItsWarning(
                    code="tracker_not_ns",
                    level="warn",
                    message=(
                        f"Tracker {pose.name or kid} axis is {dev:.1f}° from N-S "
                        f"(tolerance {tol:g}°)."
                    ),
                    asset_id=kid,
                )
            )
    return out


def set_trackers_ns(block: ItsPvBlock, ids: list[str]) -> ItsPvBlock:
    """User-triggered: rotation only, centres stay put. rotation 0 = N-S."""
    from app.its_trackers import list_trackers

    wanted = set(ids)
    geos = [
        g.model_copy(update={"rotation_deg": 0.0}) if g.id in wanted else g
        for g in block.geo_trackers or []
    ]
    poses = dict(block.tracker_poses or {})
    for unit in list_trackers(block):
        if unit.id not in wanted or unit.geo:
            continue
        prev = poses.get(unit.id)
        poses[unit.id] = TrackerPose(
            x=prev.x if prev is not None else (unit.x0 + unit.x1) / 2.0,
            y=prev.y if prev is not None else (unit.y0 + unit.y1) / 2.0,
            rotation_deg=0.0,
            name=(prev.name if prev is not None else None) or unit.name,
        )
    return block.model_copy(update={"geo_trackers": geos, "tracker_poses": poses, "rotation_north_cw": True})
