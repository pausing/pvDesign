"""User-triggered Placement arrange: stack N-S, row E-W, grid, align, distribute.

Works in local metres. Optimize/Distribute-to-CB must not call this.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Optional, Sequence

from app.its_snap import snap_point
from app.models import ItsPlacementSettings, ItsPvBlock, TrackerPose

Anchor = Literal["first", "north", "west"]
SortOrder = Literal["current", "id", "x", "y"]
NsDir = Literal["south", "north"]
EwDir = Literal["east", "west"]
Align = Literal["left", "right", "center_x", "top", "bottom", "center_y"]


@dataclass(frozen=True)
class ArrangeGeom:
    id: str
    cx: float
    cy: float
    length: float
    width: float
    rotation: float


@dataclass(frozen=True)
class ArrangePose:
    id: str
    x: float
    y: float
    rotation: float


def _sort(items: Sequence[ArrangeGeom], order: SortOrder, current_ids: Sequence[str]) -> list[ArrangeGeom]:
    by_id = {g.id: g for g in items}
    if order == "current":
        return [by_id[i] for i in current_ids if i in by_id]
    if order == "id":
        return sorted(items, key=lambda g: g.id)
    if order == "x":
        return sorted(items, key=lambda g: (g.cx, g.cy, g.id))
    return sorted(items, key=lambda g: (g.cy, g.cx, g.id))


def _anchor(
    items: Sequence[ArrangeGeom],
    mode: Anchor,
    current_ids: Sequence[str],
    y_up: bool = False,
) -> ArrangeGeom:
    if mode == "north":
        return max(items, key=lambda g: (g.cy, -g.cx, g.id)) if y_up else min(items, key=lambda g: (g.cy, g.cx, g.id))
    if mode == "west":
        return min(items, key=lambda g: (g.cx, g.cy, g.id))
    by_id = {g.id: g for g in items}
    for i in current_ids:
        if i in by_id:
            return by_id[i]
    return items[0]


def _snap_many(
    poses: list[ArrangePose],
    settings: Optional[ItsPlacementSettings],
    others: Iterable[tuple[float, float, float, float, float]] = (),
) -> list[ArrangePose]:
    if settings is None or not (settings.magnet or settings.snap_to_asset):
        return poses
    cfg = settings.model_dump()
    rest = list(others)
    out: list[ArrangePose] = []
    for p in poses:
        nx, ny = snap_point(p.x, p.y, cfg, others=rest)
        out.append(ArrangePose(p.id, nx, ny, p.rotation))
        rest.append((nx, ny, 0.1, 0.1, 0.0))
    return out


def _south_sign(y_up: bool) -> float:
    # North-up metres: south decreases Y. Canvas Y-down: south increases Y.
    return -1.0 if y_up else 1.0


def stack_ns(
    items: Sequence[ArrangeGeom],
    current_ids: Sequence[str],
    *,
    gap: float = 0.5,
    direction: NsDir = "south",
    anchor: Anchor = "first",
    sort: SortOrder = "current",
    settings: Optional[ItsPlacementSettings] = None,
    y_up: bool = False,
) -> list[ArrangePose]:
    ordered = _sort(items, sort, current_ids)
    if not ordered:
        return []
    anc = _anchor(ordered, anchor, current_ids, y_up)
    rest = [g for g in ordered if g.id != anc.id]
    y_sign = _south_sign(y_up) if direction == "south" else -_south_sign(y_up)
    poses = [ArrangePose(anc.id, anc.cx, anc.cy, 0.0)]
    cursor = anc.cy
    prev_half = anc.length / 2.0
    for g in rest:
        cursor = cursor + y_sign * (prev_half + g.length / 2.0 + max(gap, 0.0))
        poses.append(ArrangePose(g.id, anc.cx, cursor, 0.0))
        prev_half = g.length / 2.0
    return _snap_many(poses, settings)


def row_ew(
    items: Sequence[ArrangeGeom],
    current_ids: Sequence[str],
    *,
    pitch: float,
    direction: EwDir = "east",
    anchor: Anchor = "first",
    sort: SortOrder = "current",
    settings: Optional[ItsPlacementSettings] = None,
) -> list[ArrangePose]:
    ordered = _sort(items, sort, current_ids)
    if not ordered:
        return []
    anc = _anchor(ordered, anchor, current_ids, False)
    rest = [g for g in ordered if g.id != anc.id]
    x_sign = -1.0 if direction == "west" else 1.0
    step = max(pitch, 0.01)
    poses = [ArrangePose(anc.id, anc.cx, anc.cy, 0.0)]
    x = anc.cx
    for i, g in enumerate(rest, start=1):
        x = anc.cx + x_sign * step * i
        poses.append(ArrangePose(g.id, x, anc.cy, 0.0))
    return _snap_many(poses, settings)


def grid_nm(
    items: Sequence[ArrangeGeom],
    current_ids: Sequence[str],
    *,
    columns: int,
    pitch_x: float,
    gap_y: float,
    anchor: Anchor = "first",
    sort: SortOrder = "current",
    settings: Optional[ItsPlacementSettings] = None,
    y_up: bool = False,
) -> list[ArrangePose]:
    ordered = _sort(items, sort, current_ids)
    if not ordered:
        return []
    cols = max(1, int(columns))
    anc = _anchor(ordered, anchor, current_ids, y_up)
    rest = [g for g in ordered if g.id != anc.id]
    seq = [anc, *rest]
    poses: list[ArrangePose] = []
    row_len = seq[0].length
    south = _south_sign(y_up)
    for i, g in enumerate(seq):
        col = i % cols
        row = i // cols
        x = anc.cx + col * max(pitch_x, 0.01)
        y = anc.cy + row * south * (row_len + max(gap_y, 0.0))
        poses.append(ArrangePose(g.id, x, y, 0.0))
    return _snap_many(poses, settings)


def align_poses(
    items: Sequence[ArrangeGeom],
    mode: Align,
    *,
    settings: Optional[ItsPlacementSettings] = None,
    y_up: bool = False,
) -> list[ArrangePose]:
    if not items:
        return []
    xs = [g.cx for g in items]
    ys = [g.cy for g in items]
    north = max(ys) if y_up else min(ys)
    south = min(ys) if y_up else max(ys)
    target_x = {"left": min(xs), "right": max(xs), "center_x": sum(xs) / len(xs)}.get(mode)
    target_y = {"top": north, "bottom": south, "center_y": sum(ys) / len(ys)}.get(mode)
    poses: list[ArrangePose] = []
    for g in items:
        x = target_x if target_x is not None else g.cx
        y = target_y if target_y is not None else g.cy
        poses.append(ArrangePose(g.id, x, y, g.rotation))
    return _snap_many(poses, settings)


def distribute_poses(
    items: Sequence[ArrangeGeom],
    axis: Literal["x", "y"],
    current_ids: Sequence[str],
    *,
    settings: Optional[ItsPlacementSettings] = None,
) -> list[ArrangePose]:
    ordered = sorted(items, key=lambda g: (g.cx if axis == "x" else g.cy, g.id))
    if len(ordered) < 3:
        return [ArrangePose(g.id, g.cx, g.cy, g.rotation) for g in ordered]
    lo = ordered[0]
    hi = ordered[-1]
    n = len(ordered) - 1
    poses: list[ArrangePose] = []
    for i, g in enumerate(ordered):
        t = i / n
        if axis == "x":
            poses.append(ArrangePose(g.id, lo.cx + (hi.cx - lo.cx) * t, g.cy, g.rotation))
        else:
            poses.append(ArrangePose(g.id, g.cx, lo.cy + (hi.cy - lo.cy) * t, g.rotation))
    _ = current_ids
    return _snap_many(poses, settings)


def match_rotation(items: Sequence[ArrangeGeom], current_ids: Sequence[str]) -> list[ArrangePose]:
    if not items:
        return []
    by_id = {g.id: g for g in items}
    src = next((by_id[i] for i in current_ids if i in by_id), items[0])
    return [ArrangePose(g.id, g.cx, g.cy, src.rotation) for g in items]


def mirror_poses(
    items: Sequence[ArrangeGeom],
    axis: Literal["x", "y"],
    current_ids: Sequence[str],
    *,
    settings: Optional[ItsPlacementSettings] = None,
) -> list[ArrangePose]:
    if not items:
        return []
    by_id = {g.id: g for g in items}
    anc = next((by_id[i] for i in current_ids if i in by_id), items[0])
    poses: list[ArrangePose] = []
    for g in items:
        if axis == "x":
            poses.append(ArrangePose(g.id, 2 * anc.cx - g.cx, g.cy, (-g.rotation) % 360.0))
        else:
            poses.append(ArrangePose(g.id, g.cx, 2 * anc.cy - g.cy, (180.0 - g.rotation) % 360.0))
    return _snap_many(poses, settings)


def apply_poses_to_block(block: ItsPvBlock, poses: Sequence[ArrangePose]) -> ItsPvBlock:
    """Write arranged centres/rotations. Does not run on Optimize/Distribute."""
    from app.its_design import recompute_string_starts
    from app.its_trackers import list_trackers

    by = {p.id: p for p in poses}
    geos = [
        g.model_copy(update={"x": by[g.id].x, "y": by[g.id].y, "rotation_deg": by[g.id].rotation})
        if g.id in by
        else g
        for g in block.geo_trackers or []
    ]
    tposes = dict(block.tracker_poses or {})
    for unit in list_trackers(block):
        if unit.id not in by or unit.geo:
            continue
        p = by[unit.id]
        prev = tposes.get(unit.id)
        tposes[unit.id] = TrackerPose(
            x=p.x,
            y=p.y,
            rotation_deg=p.rotation,
            name=(prev.name if prev is not None else None) or unit.name,
        )
    items = [
        item.model_copy(update={"x": by[item.id].x, "y": by[item.id].y, "rotation_deg": by[item.id].rotation})
        if item.id in by and item.kind != "table"
        else item
        for item in block.items
    ]
    working = block.model_copy(
        update={"geo_trackers": geos, "tracker_poses": tposes, "items": items, "rotation_north_cw": True}
    )
    return recompute_string_starts(working)


def default_row_pitch_m(block: ItsPvBlock, extra_gap: float = 0.5) -> float:
    tracker = next((s for s in block.catalog if s.kind == "tracker"), None)
    width = tracker.table_width_m if tracker and tracker.table_width_m and tracker.table_width_m > 0 else 2.4
    settings = block.placement_settings
    if settings and settings.row_pitch_m and settings.row_pitch_m > 0:
        return float(settings.row_pitch_m)
    return width + extra_gap
