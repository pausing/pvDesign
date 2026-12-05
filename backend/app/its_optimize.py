"""Capacitated box placement that minimizes Manhattan cable cost.

Algorithm (capacitated p-median / facility location):
  1. Initialize facilities with (a) existing positions, (b) a row-sweep, or
     (c) capacity-aware k-means++ of demand points. Several restarts share a
     deterministic Random(seed).
  2. Alternate:
       (a) capacitated assignment of children to boxes — greedy by Manhattan
           cost with remaining input/current capacity, then local reassign and
           pairwise swaps (regret-style improvement);
       (b) relocate each box to the L1 (coordinate-wise weighted) median of
           its assigned strings' nearest tracker ends, then snap.
  3. Keep the lowest-cost restart. Optionally try k .. k+N boxes.

Snap rule (SNAP_RULE): each box *anchor* snaps to the nearest free candidate
that is not inside a tracker cell:
  (1) points just outside each tracker-row's left and right module ends,
  (2) points in the gap above/below each table field,
  (3) a coarse grid over the layout bounding box excluding occupied tracker
      inner rectangles.
Candidates closer than 18 px to an already placed box are skipped. The
placed item's (x, y) is the snapped anchor minus the kind's anchor offset
(see asset_anchor).

Hard constraint: tracker geometry is never modified. Grid table fields and
DXF geo_trackers (position, rotation, length/width) stay as the plant had
them; only combiner / next-level boxes and parent_of may change.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional
from uuid import uuid4

from app.geo import (
    GEO_BOX_CLEAR_M,
    GEO_GRID_STEP_M,
    GEO_OUTSET_M,
    geo_bbox,
    has_geo,
    point_in_obb,
)
from app.its_design import (
    TABLE_CELL_H_PX,
    TABLE_CELL_W_PX,
    TABLE_INNER_H_PX,
    TABLE_INNER_W_PX,
    TABLE_PAD_PX,
    asset_anchor,
    auto_assign_nearest,
    capacity_of,
    connection_levels,
    first_spec,
    instance_ids,
    instances_for_level,
    is_string_level,
    item_kind_for_level,
    items_of,
    level_by_id,
    lock_tracker_geometry,
    parent_of_map,
    prepare_block,
    set_parent_of,
    string_current,
    subtree_current,
    table_scale_m_per_px,
    tracker_ends_for_string,
)
from app.models import (
    ItsElectricalLevel,
    ItsOptimizeFill,
    ItsOptimizeMetrics,
    ItsOptimizeRequest,
    ItsOptimizeResult,
    ItsOptimizeSettings,
    ItsPlacedItem,
    ItsPvBlock,
)

SNAP_RULE = (
    "Each box anchor snaps to the nearest free candidate outside every table "
    "field: (1) points just outside each tracker-row’s left and right module ends, "
    "(2) points in the gap above/below each table field, (3) a coarse grid over "
    "the layout bounding box excluding an inflated table rectangle (so the 70×40 "
    "combiner glyph does not sit on modules). Candidates closer than 76 px to an "
    "already placed box are skipped; anchors are clamped onto the canvas."
)
SNAP_RULE_GEO = (
    "Georeferenced layout: each box snaps in metres to the nearest free candidate "
    "that does not overlap a tracker footprint: (1) points just beyond each tracker "
    "axis end, (2) points in the row gap perpendicular to the axis, (3) a coarse "
    "grid over the plant bounding box. Cable length is Manhattan in metres (true "
    "CRS distances); Euclidean length is stored for reference."
)

_SNAP_CLEAR_PX = 76.0
_GRID_STEP_PX = 20.0
_OUTSET_PX = 44.0
_MAX_ITERS = 20
_LOCAL_PASSES = 10
_RESTARTS = 6
_EPS = 1e-9

_ANCHOR_OFFSET = {
    "its": (44.0, 26.0),
    "sectioning_box": (32.0, 20.0),
    "string_box": (28.0, 18.0),
    "node": (24.0, 18.0),
}


@dataclass
class Demand:
    id: str
    ends: tuple[tuple[float, float], ...]
    sx: float
    sy: float
    current: float
    weight: float = 1.0
    inputs: int = 1
    member_ids: tuple[str, ...] = ()

    def members(self) -> tuple[str, ...]:
        return self.member_ids if self.member_ids else (self.id,)


@dataclass
class Site:
    x: float
    y: float
    cap_inputs: int
    cap_current: Optional[float]


@dataclass
class HopPlan:
    assignment: dict[str, str]
    sites: list[Site]
    length_m: float
    unassigned: list[str]
    fills: list[tuple[int, int, float, float]]  # used, cap, current, length


@dataclass
class _SearchBest:
    cost: float = math.inf
    assignment: dict[int, int] = field(default_factory=dict)
    sites: list[Site] = field(default_factory=list)
    unassigned: list[int] = field(default_factory=list)


def default_optimize_settings() -> ItsOptimizeSettings:
    return ItsOptimizeSettings()


def _kind_offset(kind: str) -> tuple[float, float]:
    return _ANCHOR_OFFSET.get(kind, (24.0, 18.0))


def _mean_scale(block: ItsPvBlock) -> tuple[float, float]:
    tracker = first_spec(block, "tracker")
    return table_scale_m_per_px(tracker, block)


def _scale_for_string(block: ItsPvBlock, string_id: str) -> tuple[float, float]:
    if has_geo(block):
        return table_scale_m_per_px(None, block)
    string = next((s for s in block.strings if s.id == string_id), None)
    specs = {spec.id: spec for spec in block.catalog}
    tracker = first_spec(block, "tracker")
    if string and string.table_id:
        table = next((item for item in items_of(block, "table") if item.id == string.table_id), None)
        if table and table.spec_id and table.spec_id in specs:
            tracker = specs[table.spec_id]
    return table_scale_m_per_px(tracker, block)


def manhattan_to_point(
    ends: tuple[tuple[float, float], ...], sx: float, sy: float, x: float, y: float
) -> tuple[float, tuple[float, float]]:
    best = math.inf
    best_end = ends[0]
    for ex, ey in ends:
        dist = abs(ex - x) * sx + abs(ey - y) * sy
        if dist < best:
            best = dist
            best_end = (ex, ey)
    return best, best_end


def _nearest_end(demand: Demand, x: float, y: float) -> tuple[float, tuple[float, float]]:
    return manhattan_to_point(demand.ends, demand.sx, demand.sy, x, y)


def _occupied_tracker_rects(block: ItsPvBlock) -> list[tuple[float, float, float, float]]:
    rects: list[tuple[float, float, float, float]] = []
    for table in items_of(block, "table"):
        for row in range(table.rows):
            for col in range(table.tables_per_row):
                x = table.x + TABLE_PAD_PX + col * TABLE_CELL_W_PX
                y = table.y + TABLE_PAD_PX + row * TABLE_CELL_H_PX
                rects.append((x, y, x + TABLE_INNER_W_PX, y + TABLE_INNER_H_PX))
    return rects


def _inside_rect(x: float, y: float, rect: tuple[float, float, float, float], pad: float = 2.0) -> bool:
    x0, y0, x1, y1 = rect
    return (x0 - pad) <= x <= (x1 + pad) and (y0 - pad) <= y <= (y1 + pad)


def _geo_snap_candidates(block: ItsPvBlock) -> list[tuple[float, float]]:
    """Anchors in metres: tracker ends, row gaps, coarse grid off footprints."""
    seen: set[tuple[int, int]] = set()
    points: list[tuple[float, float]] = []

    def add(x: float, y: float) -> None:
        if any(point_in_obb(x, y, t, pad=0.4) for t in block.geo_trackers):
            return
        key = (int(round(x * 4)), int(round(y * 4)))
        if key in seen:
            return
        seen.add(key)
        points.append((x, y))

    for t in block.geo_trackers:
        rad = math.radians(t.rotation_deg)
        c, s = math.cos(rad), math.sin(rad)
        along = t.length_m / 2.0 + GEO_OUTSET_M
        across = t.width_m / 2.0 + GEO_OUTSET_M
        add(t.x + c * along, t.y + s * along)
        add(t.x - c * along, t.y - s * along)
        add(t.x - s * across, t.y + c * across)
        add(t.x + s * across, t.y - c * across)
        for frac in (-0.5, 0.0, 0.5):
            px = t.x + c * (t.length_m * frac / 2.0)
            py = t.y + s * (t.length_m * frac / 2.0)
            add(px - s * across, py + c * across)
            add(px + s * across, py - c * across)

    min_x, min_y, max_x, max_y = geo_bbox(block)
    min_x -= 12
    min_y -= 12
    max_x += 12
    max_y += 12
    x = min_x
    while x <= max_x:
        y = min_y
        while y <= max_y:
            add(x, y)
            y += GEO_GRID_STEP_M
        x += GEO_GRID_STEP_M
    if not points:
        points.append((0.0, 0.0))
    return points


def snap_candidates(block: ItsPvBlock) -> list[tuple[float, float]]:
    """Valid box-anchor candidates (see SNAP_RULE)."""
    if has_geo(block):
        return _geo_snap_candidates(block)
    rects = _occupied_tracker_rects(block)
    seen: set[tuple[int, int]] = set()
    points: list[tuple[float, float]] = []

    def add(x: float, y: float) -> None:
        if any(_inside_rect(x, y, rect) for rect in rects):
            return
        key = (int(round(x * 2)), int(round(y * 2)))
        if key in seen:
            return
        seen.add(key)
        points.append((x, y))

    tables = items_of(block, "table")
    # Inflate by combiner-box extent around the anchor (70×40, offset 28×18)
    # so the placed rectangle stays off the table field.
    field_rects = [
        (
            table.x - 44,
            table.y - 24,
            table.x + table.tables_per_row * TABLE_CELL_W_PX + 30,
            table.y + table.rows * TABLE_CELL_H_PX + 22,
        )
        for table in tables
    ]

    def add_outside(x: float, y: float) -> None:
        if any(_inside_rect(x, y, rect, pad=0) for rect in field_rects):
            return
        add(x, y)

    for table in tables:
        field_w = table.tables_per_row * TABLE_CELL_W_PX
        field_h = table.rows * TABLE_CELL_H_PX
        for row in range(table.rows):
            y = table.y + TABLE_PAD_PX + row * TABLE_CELL_H_PX + TABLE_INNER_H_PX / 2
            add_outside(table.x - _OUTSET_PX, y)
            add_outside(table.x + field_w + _OUTSET_PX, y)
        for col in range(table.tables_per_row):
            x = table.x + TABLE_PAD_PX + col * TABLE_CELL_W_PX + TABLE_INNER_W_PX / 2
            add_outside(x, table.y - _OUTSET_PX)
            add_outside(x, table.y + field_h + _OUTSET_PX)

    if tables:
        xs = [table.x for table in tables] + [
            table.x + table.tables_per_row * TABLE_CELL_W_PX for table in tables
        ]
        ys = [table.y for table in tables] + [table.y + table.rows * TABLE_CELL_H_PX for table in tables]
        min_x, max_x = min(xs) - 48, max(xs) + 48
        min_y, max_y = min(ys) - 48, max(ys) + 48
        x = min_x
        while x <= max_x:
            y = min_y
            while y <= max_y:
                add_outside(x, y)
                y += _GRID_STEP_PX
            x += _GRID_STEP_PX
    if not points:
        points.append((80.0, 80.0))
    return points


def snap_anchor(
    x: float,
    y: float,
    candidates: list[tuple[float, float]],
    taken: list[tuple[float, float]],
    sx: float,
    sy: float,
    *,
    geo: bool = False,
) -> tuple[float, float]:
    clear = GEO_BOX_CLEAR_M if geo else _SNAP_CLEAR_PX

    def blocked(cx: float, cy: float) -> bool:
        for tx, ty in taken:
            if abs(cx - tx) + abs(cy - ty) < clear:
                return True
        return False

    ranked = sorted(
        candidates,
        key=lambda p: (abs(p[0] - x) * sx + abs(p[1] - y) * sy, p[0], p[1]),
    )
    for cx, cy in ranked:
        if not blocked(cx, cy):
            return (cx, cy) if geo else (max(36.0, cx), max(28.0, cy))
    if ranked:
        return (ranked[0][0], ranked[0][1]) if geo else (max(36.0, ranked[0][0]), max(28.0, ranked[0][1]))
    return (x, y) if geo else (max(36.0, x), max(28.0, y))


def _weighted_median(values: list[float], weights: list[float]) -> float:
    if not values:
        return 0.0
    order = sorted(range(len(values)), key=lambda i: values[i])
    total = sum(weights) or 1.0
    acc = 0.0
    for i in order:
        acc += weights[i]
        if acc * 2.0 >= total - _EPS:
            return values[i]
    return values[order[-1]]


def relocate_site_given_anchor(
    demands: list[Demand], member_idx: list[int], ax: float, ay: float, sx_mean: float, sy_mean: float
) -> tuple[float, float]:
    if not member_idx:
        return ax, ay
    xs: list[float] = []
    ys: list[float] = []
    ws: list[float] = []
    for i in member_idx:
        d = demands[i]
        _, end = _nearest_end(d, ax, ay)
        xs.append(end[0] * d.sx)
        ys.append(end[1] * d.sy)
        ws.append(d.weight)
    mx = _weighted_median(xs, ws)
    my = _weighted_median(ys, ws)
    return mx / (sx_mean or 1.0), my / (sy_mean or 1.0)


def _can_fit(site: Site, used_in: int, used_i: float, extra_in: int, extra_i: float) -> bool:
    if used_in + extra_in > site.cap_inputs:
        return False
    if site.cap_current is not None and used_i + extra_i > site.cap_current + 1e-6:
        return False
    return True


def assign_capacitated(
    demands: list[Demand], sites: list[Site]
) -> tuple[dict[int, int], list[int], list[float]]:
    """Greedy min-cost assignment + reassign/swap improvement. Returns map, leftovers, per-site length."""
    n, k = len(demands), len(sites)
    if n == 0 or k == 0:
        return {}, list(range(n)), [0.0] * k

    costs = [
        [_nearest_end(demands[i], sites[j].x, sites[j].y)[0] * max(1, demands[i].inputs) for j in range(k)]
        for i in range(n)
    ]
    order = sorted(range(n), key=lambda i: (min(costs[i]), demands[i].id))
    assignment: dict[int, int] = {}
    used_in = [0] * k
    used_i = [0.0] * k
    leftover: list[int] = []

    for i in order:
        extra_in = max(1, demands[i].inputs)
        ranked = sorted(range(k), key=lambda j: (costs[i][j], j))
        placed = False
        for j in ranked:
            if _can_fit(sites[j], used_in[j], used_i[j], extra_in, demands[i].current):
                assignment[i] = j
                used_in[j] += extra_in
                used_i[j] += demands[i].current
                placed = True
                break
        if not placed:
            leftover.append(i)

    def try_move(i: int, j2: int) -> bool:
        j = assignment.get(i)
        if j is None or j == j2:
            return False
        extra_in = max(1, demands[i].inputs)
        if not _can_fit(sites[j2], used_in[j2], used_i[j2], extra_in, demands[i].current):
            return False
        if costs[i][j2] >= costs[i][j] - _EPS:
            return False
        used_in[j] -= extra_in
        used_i[j] -= demands[i].current
        used_in[j2] += extra_in
        used_i[j2] += demands[i].current
        assignment[i] = j2
        return True

    def rebuild_members() -> list[list[int]]:
        buckets: list[list[int]] = [[] for _ in range(k)]
        for i, j in assignment.items():
            buckets[j].append(i)
        return buckets

    members = rebuild_members()
    for _ in range(_LOCAL_PASSES):
        moved = False
        for i in order:
            if i not in assignment:
                continue
            ranked = sorted(range(k), key=lambda j: (costs[i][j], j))
            for j2 in ranked[: min(8, k)]:
                if try_move(i, j2):
                    moved = True
                    break
        members = rebuild_members()
        for i in order:
            if i not in assignment:
                continue
            j = assignment[i]
            ranked = sorted(range(k), key=lambda jj: (costs[i][jj], jj))
            for j2 in ranked[: min(5, k)]:
                if j2 == j:
                    continue
                best_swap: Optional[int] = None
                best_delta = -_EPS
                for i2 in list(members[j2]):
                    if i2 not in assignment:
                        continue
                    in_j = used_in[j] - demands[i].inputs + demands[i2].inputs
                    in_j2 = used_in[j2] - demands[i2].inputs + demands[i].inputs
                    if in_j > sites[j].cap_inputs or in_j2 > sites[j2].cap_inputs:
                        continue
                    cur_j = used_i[j] - demands[i].current + demands[i2].current
                    cur_j2 = used_i[j2] - demands[i2].current + demands[i].current
                    if sites[j].cap_current is not None and cur_j > sites[j].cap_current + 1e-6:
                        continue
                    if sites[j2].cap_current is not None and cur_j2 > sites[j2].cap_current + 1e-6:
                        continue
                    delta = (costs[i][j2] + costs[i2][j]) - (costs[i][j] + costs[i2][j2])
                    if delta < best_delta:
                        best_delta = delta
                        best_swap = i2
                if best_swap is not None:
                    i2 = best_swap
                    used_in[j] = used_in[j] - demands[i].inputs + demands[i2].inputs
                    used_in[j2] = used_in[j2] - demands[i2].inputs + demands[i].inputs
                    used_i[j] = used_i[j] - demands[i].current + demands[i2].current
                    used_i[j2] = used_i[j2] - demands[i2].current + demands[i].current
                    assignment[i] = j2
                    assignment[i2] = j
                    members[j].remove(i)
                    members[j2].remove(i2)
                    members[j].append(i2)
                    members[j2].append(i)
                    moved = True
                    j = j2
        members = rebuild_members()
        if not moved:
            break

    # Rebuild leftover in stable id order
    leftover = sorted([i for i in range(n) if i not in assignment], key=lambda i: demands[i].id)
    lengths = [0.0] * k
    for i, j in assignment.items():
        lengths[j] += costs[i][j]
    return assignment, leftover, lengths


def _kmeanspp_sites(
    demands: list[Demand], k: int, cap_inputs: int, cap_current: Optional[float], rng: random.Random
) -> list[Site]:
    n = len(demands)
    if n == 0:
        return [Site(80.0, 80.0, cap_inputs, cap_current) for _ in range(k)]
    centers: list[tuple[float, float]] = []
    first = rng.randrange(n)
    d0 = demands[first]
    centers.append((sum(p[0] for p in d0.ends) / len(d0.ends), sum(p[1] for p in d0.ends) / len(d0.ends)))
    min_d = [math.inf] * n
    for _ in range(1, k):
        cx, cy = centers[-1]
        for i, dem in enumerate(demands):
            dist, _ = _nearest_end(dem, cx, cy)
            if dist < min_d[i]:
                min_d[i] = dist
        total = sum(d * d for d in min_d) or 1.0
        pick = rng.random() * total
        acc = 0.0
        chosen = n - 1
        for i, dist in enumerate(min_d):
            acc += dist * dist
            if acc >= pick:
                chosen = i
                break
        dem = demands[chosen]
        centers.append((sum(p[0] for p in dem.ends) / len(dem.ends), sum(p[1] for p in dem.ends) / len(dem.ends)))
    return [Site(x, y, cap_inputs, cap_current) for x, y in centers]


def _sweep_sites(
    demands: list[Demand], k: int, cap_inputs: int, cap_current: Optional[float]
) -> list[Site]:
    if not demands:
        return [Site(80.0, 80.0, cap_inputs, cap_current) for _ in range(k)]
    ordered = sorted(
        range(len(demands)),
        key=lambda i: (demands[i].ends[0][1], demands[i].ends[0][0], demands[i].id),
    )
    sites: list[Site] = []
    for j in range(k):
        start = int(round(j * len(ordered) / k))
        end = int(round((j + 1) * len(ordered) / k))
        chunk = ordered[start:end] or [ordered[min(j, len(ordered) - 1)]]
        xs = [demands[i].ends[0][0] for i in chunk]
        ys = [demands[i].ends[0][1] for i in chunk]
        sites.append(Site(_weighted_median(xs, [1.0] * len(xs)), _weighted_median(ys, [1.0] * len(ys)), cap_inputs, cap_current))
    return sites


def _score_assignment(
    demands: list[Demand],
    sites: list[Site],
    assignment: dict[int, int],
    cable_per_m: float,
    box_cost: float,
) -> float:
    length = 0.0
    for i, j in assignment.items():
        length += _nearest_end(demands[i], sites[j].x, sites[j].y)[0] * max(1, demands[i].inputs)
    used = {j for j in assignment.values()}
    return length * cable_per_m + len(used) * box_cost


def locate_and_assign(
    demands: list[Demand],
    k: int,
    cap_inputs: int,
    cap_current: Optional[float],
    *,
    candidates: list[tuple[float, float]],
    sx_mean: float,
    sy_mean: float,
    cable_per_m: float,
    box_cost: float,
    seed: int,
    initial: Optional[list[Site]] = None,
    geo: bool = False,
) -> _SearchBest:
    best = _SearchBest()

    inits: list[list[Site]] = []
    if initial and len(initial) == k:
        inits.append(initial)
    inits.append(_sweep_sites(demands, k, cap_inputs, cap_current))
    for r in range(_RESTARTS):
        inits.append(_kmeanspp_sites(demands, k, cap_inputs, cap_current, random.Random(seed * 1009 + r + 1)))

    for restart, start in enumerate(inits):
        sites = [
            Site(s.x, s.y, cap_inputs, cap_current) for s in start
        ]
        taken: list[tuple[float, float]] = []
        snapped: list[Site] = []
        for site in sites:
            x, y = snap_anchor(site.x, site.y, candidates, taken, sx_mean, sy_mean, geo=geo)
            taken.append((x, y))
            snapped.append(Site(x, y, cap_inputs, cap_current))
        sites = snapped
        last_cost = math.inf
        for _ in range(_MAX_ITERS):
            assignment, leftover, _lengths = assign_capacitated(demands, sites)
            cost = _score_assignment(demands, sites, assignment, cable_per_m, box_cost)
            if leftover:
                cost += 1e6 * len(leftover)
            if cost < best.cost - _EPS:
                best = _SearchBest(
                    cost=cost,
                    assignment=dict(assignment),
                    sites=[Site(s.x, s.y, s.cap_inputs, s.cap_current) for s in sites],
                    unassigned=list(leftover),
                )
            if cost > last_cost - _EPS:
                break
            last_cost = cost
            members: list[list[int]] = [[] for _ in sites]
            for i, j in assignment.items():
                members[j].append(i)
            taken = []
            next_sites: list[Site] = []
            for j, site in enumerate(sites):
                mx, my = relocate_site_given_anchor(demands, members[j], site.x, site.y, sx_mean, sy_mean)
                if not members[j]:
                    mx, my = site.x, site.y
                x, y = snap_anchor(mx, my, candidates, taken, sx_mean, sy_mean, geo=geo)
                taken.append((x, y))
                next_sites.append(Site(x, y, cap_inputs, cap_current))
            if all(abs(a.x - b.x) < 0.5 and abs(a.y - b.y) < 0.5 for a, b in zip(sites, next_sites)):
                sites = next_sites
                break
            sites = next_sites
        _ = restart
    return best


def _demands_for_strings(block: ItsPvBlock) -> list[Demand]:
    """One demand per tracker so Optimize never splits a table cell / geo tracker."""
    from app.its_trackers import list_trackers

    out: list[Demand] = []
    for unit in list_trackers(block):
        out.append(
            Demand(
                id=unit.id,
                ends=(unit.left, unit.right),
                sx=unit.sx,
                sy=unit.sy,
                current=unit.current,
                weight=float(unit.inputs),
                inputs=unit.inputs,
                member_ids=unit.string_ids,
            )
        )
    if out:
        return out
    for string in block.strings:
        left, right = tracker_ends_for_string(block, string)
        sx, sy = _scale_for_string(block, string.id)
        out.append(
            Demand(
                id=string.id,
                ends=(left, right),
                sx=sx,
                sy=sy,
                current=string_current(block, string.id),
                member_ids=(string.id,),
            )
        )
    return out


def _demands_for_items(block: ItsPvBlock, items: list[ItsPlacedItem], sx: float, sy: float) -> list[Demand]:
    out: list[Demand] = []
    for item in items:
        ax, ay = asset_anchor(item, block)
        out.append(
            Demand(
                id=item.id,
                ends=((ax, ay),),
                sx=sx,
                sy=sy,
                current=subtree_current(block, item.id),
            )
        )
    return out


def _capacity_tuple(block: ItsPvBlock, items: list[ItsPlacedItem], max_inputs: Optional[int]) -> tuple[int, Optional[float]]:
    cap_in = max_inputs
    cap_i: Optional[float] = None
    if items:
        spec_in, spec_i = capacity_of(block, items[0])
        if cap_in is None:
            cap_in = spec_in
        cap_i = spec_i
        for item in items:
            _in, _i = capacity_of(block, item)
            if _i is not None:
                cap_i = min(cap_i, _i) if cap_i is not None else _i
    if cap_in is None or cap_in < 1:
        cap_in = max(1, math.ceil(len(block.strings) / max(len(items), 1)) if items else 16)
    return cap_in, cap_i


def _metrics(
    *,
    string_length_m: float,
    string_cost: float,
    downstream_length_m: float,
    downstream_cost: float,
    box_count: int,
    box_cost_total: float,
    unassigned: int,
) -> ItsOptimizeMetrics:
    return ItsOptimizeMetrics(
        string_length_m=round(string_length_m, 3),
        string_cost=round(string_cost, 3),
        downstream_length_m=round(downstream_length_m, 3),
        downstream_cost=round(downstream_cost, 3),
        box_count=box_count,
        box_cost_total=round(box_cost_total, 3),
        total_cost=round(string_cost + downstream_cost + box_cost_total, 3),
        unassigned=unassigned,
    )


def _string_length_m(block: ItsPvBlock) -> float:
    prepared = prepare_block(block)
    return sum(s.cable_length_m or 0.0 for s in prepared.strings)


def _downstream_length_m(block: ItsPvBlock, child_ids: set[str], parent_ids: set[str]) -> float:
    sx, sy = _mean_scale(block)
    parent_of = parent_of_map(block)
    by_item = {item.id: item for item in block.items}
    total = 0.0
    for child in child_ids:
        parent = parent_of.get(child)
        if parent not in parent_ids:
            continue
        c_item = by_item.get(child)
        p_item = by_item.get(parent)
        if not c_item or not p_item:
            continue
        x1, y1 = asset_anchor(c_item, block)
        x2, y2 = asset_anchor(p_item, block)
        total += abs(x1 - x2) * sx + abs(y1 - y2) * sy
    return total


def _expand_assignment(demands: list[Demand], demand_to_box: dict[str, str]) -> dict[str, str]:
    expanded: dict[str, str] = {}
    for demand in demands:
        parent = demand_to_box.get(demand.id)
        if not parent:
            continue
        for mid in demand.members():
            expanded[mid] = parent
    return expanded


def _plan_from_search(
    demands: list[Demand],
    search: _SearchBest,
    box_ids: list[str],
) -> HopPlan:
    assignment: dict[str, str] = {}
    for i, j in search.assignment.items():
        assignment[demands[i].id] = box_ids[j]
    assignment = _expand_assignment(demands, assignment)
    unassigned = [mid for i in search.unassigned for mid in demands[i].members()]
    used: dict[int, list[int]] = defaultdict(list)
    for i, j in search.assignment.items():
        used[j].append(i)
    fills: list[tuple[int, int, float, float]] = []
    length = 0.0
    for j, site in enumerate(search.sites):
        members = used.get(j, [])
        used_n = sum(demands[i].inputs for i in members)
        current = sum(demands[i].current for i in members)
        hop_len = sum(_nearest_end(demands[i], site.x, site.y)[0] * demands[i].inputs for i in members)
        length += hop_len
        fills.append((used_n, site.cap_inputs, current, hop_len))
    return HopPlan(
        assignment=assignment,
        sites=search.sites,
        length_m=length,
        unassigned=unassigned,
        fills=fills,
    )


def _resize_level_items(
    block: ItsPvBlock,
    level: ItsElectricalLevel,
    k: int,
    sites: list[Site],
    max_inputs: int,
) -> list[ItsPlacedItem]:
    kind = item_kind_for_level(level)
    existing = [
        item
        for item in block.items
        if item.kind == kind and (not item.level_id or item.level_id == level.id)
    ]
    existing = sorted(existing, key=lambda item: (item.sort_order, item.name, item.id))
    spec = first_spec(block, kind if kind != "node" else "string_box")
    ox, oy = (0.0, 0.0) if has_geo(block) else _kind_offset(kind)
    prefix = {"string_box": "opt-cb", "sectioning_box": "opt-sb", "its": "opt-its"}.get(kind, "opt-node")
    label = level.label.split("(")[0].strip() or "Box"
    next_items: list[ItsPlacedItem] = []
    for index in range(k):
        site = sites[index]
        x = site.x - ox
        y = site.y - oy
        if index < len(existing):
            item = existing[index]
            next_items.append(
                item.model_copy(
                    update={
                        "x": x,
                        "y": y,
                        "max_inputs": max_inputs,
                        "level_id": level.id,
                        "spec_id": spec.id if spec else item.spec_id,
                    }
                )
            )
        else:
            next_items.append(
                ItsPlacedItem(
                    id=f"{prefix}-{uuid4().hex[:8]}",
                    name=f"{label} {index + 1:02d}",
                    kind=kind,  # type: ignore[arg-type]
                    spec_id=spec.id if spec else None,
                    x=x,
                    y=y,
                    sort_order=index,
                    level_id=level.id,
                    max_inputs=max_inputs,
                )
            )
    kept_ids = {item.id for item in next_items}
    others = [
        item
        for item in block.items
        if item.id not in {e.id for e in existing} or item.id in kept_ids
    ]
    # Drop resized-away instances; keep unrelated kinds; include next_items.
    unrelated = [
        item
        for item in block.items
        if not (item.kind == kind and (not item.level_id or item.level_id == level.id))
    ]
    _ = others
    return [*unrelated, *next_items]


def _merge_parent_of(block: ItsPvBlock, hop_map: dict[str, str], child_ids: set[str], parent_ids: set[str]) -> dict[str, str]:
    merged = dict(parent_of_map(block))
    for child in child_ids:
        merged.pop(child, None)
    for child, parent in hop_map.items():
        if child in child_ids and parent in parent_ids:
            merged[child] = parent
    return merged


def _target_levels(block: ItsPvBlock, level_id: Optional[str]) -> tuple[ItsElectricalLevel, ItsElectricalLevel, Optional[ItsElectricalLevel]]:
    stack = connection_levels(block)
    if len(stack) < 2:
        raise ValueError("Need at least two electrical levels (strings and a parent) to optimize.")
    if level_id:
        parent = level_by_id(block, level_id) or next((lv for lv in stack if lv.id == level_id), None)
        if parent is None:
            raise ValueError(f"Unknown level {level_id}.")
        idx = next((i for i, lv in enumerate(stack) if lv.id == parent.id), None)
        if idx is None or idx == 0:
            # If the requested level is not on the connection stack, fall back to first parent.
            parent = stack[1]
            child = stack[0]
        else:
            child = stack[idx - 1]
    else:
        child, parent = stack[0], stack[1]
    parent_idx = next(i for i, lv in enumerate(stack) if lv.id == parent.id)
    downstream = stack[parent_idx + 1] if parent_idx + 1 < len(stack) else None
    return child, parent, downstream


def _live_fills(block: ItsPvBlock, parents: list[ItsPlacedItem], cap_in: int) -> list[ItsOptimizeFill]:
    parent_of = parent_of_map(block)
    string_by_parent: dict[str, list[str]] = defaultdict(list)
    for string in block.strings:
        box = parent_of.get(string.id)
        if box:
            string_by_parent[box].append(string.id)
    fills: list[ItsOptimizeFill] = []
    for item in parents:
        kids = [child for child, parent in parent_of.items() if parent == item.id]
        length = 0.0
        if item.kind == "string_box":
            length = sum(
                next((s.cable_length_m or 0.0 for s in block.strings if s.id == sid), 0.0)
                for sid in string_by_parent.get(item.id, [])
            )
        fills.append(
            ItsOptimizeFill(
                id=item.id,
                name=item.name,
                used=len(kids),
                capacity=cap_in,
                current_a=round(subtree_current(block, item.id), 3),
                length_m=round(length, 3),
            )
        )
    return fills


def string_cable_cost(block: ItsPvBlock, per_m: float) -> float:
    return _string_length_m(block) * per_m


def baseline_metrics(block: ItsPvBlock, settings: ItsOptimizeSettings, parent: ItsElectricalLevel, downstream: Optional[ItsElectricalLevel]) -> ItsOptimizeMetrics:
    boxes = [i for i in instances_for_level(block, parent) if isinstance(i, ItsPlacedItem)]
    child_ids = instance_ids(block, connection_levels(block)[0]) if is_string_level(connection_levels(block)[0]) else instance_ids(block, connection_levels(block)[0])
    # String length always from string.cable_length_m
    sl = _string_length_m(block)
    dl = 0.0
    if downstream:
        parent_ids = {b.id for b in boxes}
        down_ids = instance_ids(block, downstream)
        dl = _downstream_length_m(block, parent_ids, down_ids)
    return _metrics(
        string_length_m=sl,
        string_cost=sl * settings.string_cable_cost_per_m,
        downstream_length_m=dl,
        downstream_cost=dl * settings.downstream_cable_cost_per_m,
        box_count=len(boxes),
        box_cost_total=len(boxes) * settings.box_cost,
        unassigned=sum(1 for sid in child_ids if parent_of_map(block).get(sid) not in {b.id for b in boxes}),
    )


def optimize_block(block: ItsPvBlock, request: ItsOptimizeRequest) -> tuple[ItsPvBlock, ItsOptimizeResult]:
    working = prepare_block(block)
    settings = ItsOptimizeSettings(
        max_inputs=request.max_inputs,
        string_cable_cost_per_m=request.string_cable_cost_per_m,
        downstream_cable_cost_per_m=request.downstream_cable_cost_per_m,
        box_cost=request.box_cost,
        extra_boxes=max(0, min(request.extra_boxes, 8)),
        box_count=request.box_count,
        optimize_downstream=request.optimize_downstream,
        seed=request.seed,
        level_id=request.level_id,
    )
    child_level, parent_level, downstream_level = _target_levels(working, request.level_id)
    existing_parents = [i for i in instances_for_level(working, parent_level) if isinstance(i, ItsPlacedItem)]
    cap_in, cap_i = _capacity_tuple(working, existing_parents, request.max_inputs)
    settings.max_inputs = cap_in

    if is_string_level(child_level):
        demands = _demands_for_strings(working)
    else:
        children = [i for i in instances_for_level(working, child_level) if isinstance(i, ItsPlacedItem)]
        sx, sy = _mean_scale(working)
        demands = _demands_for_items(working, children, sx, sy)

    n = len(demands)
    if n == 0:
        raise ValueError("No children to assign.")
    total_in = sum(max(1, d.inputs) for d in demands)
    k_min = max(1, math.ceil(total_in / cap_in))
    if cap_i is not None:
        max_cur = max((d.current for d in demands), default=0.0)
        if max_cur > 0:
            per = max(1, int(cap_i // max_cur)) if cap_i >= max_cur else 1
            k_min = max(k_min, math.ceil(n / per)) if cap_i >= max_cur else k_min
    k_user = request.box_count if request.box_count and request.box_count > 0 else k_min
    k_user = max(k_min, k_user)
    extra = settings.extra_boxes if settings.box_cost > 0 or request.extra_boxes else settings.extra_boxes
    k_hi = min(n, k_user + extra)

    candidates = snap_candidates(working)
    sx_mean, sy_mean = _mean_scale(working)
    cable = settings.string_cable_cost_per_m if is_string_level(child_level) else settings.downstream_cable_cost_per_m

    initial_sites: Optional[list[Site]] = None
    if len(existing_parents) > 0:
        padded = list(existing_parents)
        while len(padded) < k_user:
            padded.append(existing_parents[len(padded) % len(existing_parents)])
        initial_sites = [
            Site(asset_anchor(item, working)[0], asset_anchor(item, working)[1], cap_in, cap_i) for item in padded[:k_user]
        ]

    best_k_plan: Optional[tuple[int, HopPlan, float]] = None
    for k in range(k_user, k_hi + 1):
        init = initial_sites if initial_sites and len(initial_sites) == k else None
        if init is None and existing_parents:
            sweep_from_existing = [
                Site(asset_anchor(existing_parents[i % len(existing_parents)], working)[0], asset_anchor(existing_parents[i % len(existing_parents)], working)[1], cap_in, cap_i)
                for i in range(k)
            ]
            init = sweep_from_existing
        search = locate_and_assign(
            demands,
            k,
            cap_in,
            cap_i,
            candidates=candidates,
            sx_mean=sx_mean,
            sy_mean=sy_mean,
            cable_per_m=cable,
            box_cost=settings.box_cost,
            seed=settings.seed + k * 17,
            initial=init,
            geo=has_geo(working),
        )
        # Placeholder ids until resize
        fake_ids = [f"tmp-{j}" for j in range(k)]
        plan = _plan_from_search(demands, search, fake_ids)
        cost = plan.length_m * cable + k * settings.box_cost + 1e6 * len(plan.unassigned)
        if best_k_plan is None or cost < best_k_plan[2]:
            best_k_plan = (k, plan, cost)

    assert best_k_plan is not None
    k, plan, _cost = best_k_plan

    items = _resize_level_items(working, parent_level, k, plan.sites, cap_in)
    working = working.model_copy(update={"items": items})
    parent_items = [i for i in instances_for_level(working, parent_level) if isinstance(i, ItsPlacedItem)]
    parent_items = sorted(parent_items, key=lambda item: (item.sort_order, item.name, item.id))
    real_ids = [item.id for item in parent_items]
    tmp_to_real = {f"tmp-{j}": real_ids[j] for j in range(k) if j < len(real_ids)}
    hop_map = {child: tmp_to_real[pid] for child, pid in plan.assignment.items() if pid in tmp_to_real}
    child_ids = {mid for d in demands for mid in d.members()}
    parent_ids = set(real_ids)
    merged = _merge_parent_of(working, hop_map, child_ids, parent_ids)
    working = set_parent_of(working, merged)

    # Guarantee: if k matches original count, never worse than auto-assign-nearest
    # on the *original* positions — already relocated, so compare string length
    # after a Manhattan greedy at new sites vs that baseline later.

    down_plan: Optional[HopPlan] = None
    if settings.optimize_downstream and downstream_level is not None:
        working, down_plan = _optimize_downstream(
            working, parent_level, downstream_level, settings, candidates, sx_mean, sy_mean
        )

    hier = working.hierarchy
    electrical = list(hier.electrical_levels)
    next_electrical = []
    for level in electrical:
        if level.id == parent_level.id:
            next_electrical.append(level.model_copy(update={"count": k}))
        elif down_plan is not None and downstream_level and level.id == downstream_level.id:
            next_electrical.append(level.model_copy(update={"count": len(down_plan.sites)}))
        else:
            next_electrical.append(level)
    updates = {"electrical_levels": next_electrical}
    kind = item_kind_for_level(parent_level)
    if kind == "string_box":
        updates["string_box_count"] = k
    elif kind == "sectioning_box":
        updates["sectioning_box_count"] = k
    elif kind == "its":
        updates["its_count"] = k
    working = working.model_copy(update={"hierarchy": hier.model_copy(update=updates), "optimize_settings": settings})
    working = prepare_block(working)

    # Same-k fail-safe: never exceed auto-assign-nearest cable length on the original layout.
    if k == len(existing_parents) and is_string_level(child_level) and not settings.optimize_downstream:
        orig_aa, _ = auto_assign_nearest(prepare_block(block), child_level.id)
        orig_len = _string_length_m(orig_aa)
        if _string_length_m(working) > orig_len + 1e-3:
            working = orig_aa.model_copy(update={"optimize_settings": settings})
            working = prepare_block(working)
            sl_fix = orig_len
            plan = HopPlan(
                assignment={
                    child: parent
                    for child, parent in parent_of_map(working).items()
                    if child in child_ids
                },
                sites=plan.sites,
                length_m=sl_fix,
                unassigned=plan.unassigned,
                fills=plan.fills,
            )

    parent_items = [i for i in instances_for_level(working, parent_level) if isinstance(i, ItsPlacedItem)]
    parent_items = sorted(parent_items, key=lambda item: (item.sort_order, item.name, item.id))
    fills = _live_fills(working, parent_items, cap_in)
    sl = _string_length_m(working)
    dl = 0.0
    if downstream_level:
        dl = _downstream_length_m(
            working,
            {item.id for item in parent_items},
            instance_ids(working, downstream_level),
        )
    after = _metrics(
        string_length_m=sl,
        string_cost=sl * settings.string_cable_cost_per_m,
        downstream_length_m=dl,
        downstream_cost=dl * settings.downstream_cable_cost_per_m,
        box_count=len(parent_items),
        box_cost_total=len(parent_items) * settings.box_cost,
        unassigned=len(plan.unassigned) + (len(down_plan.unassigned) if down_plan else 0),
    )
    before_block = prepare_block(block)
    before = baseline_metrics(before_block, settings, parent_level, downstream_level)
    result = ItsOptimizeResult(
        before=before,
        after=after,
        fills=fills,
        unassigned=plan.unassigned,
        snap_rule=SNAP_RULE_GEO if has_geo(working) else SNAP_RULE,
        settings=settings,
        k_min=k_min,
        k_used=k,
        level_id=parent_level.id,
        downstream_level_id=downstream_level.id if downstream_level and settings.optimize_downstream else None,
    )
    working = lock_tracker_geometry(block, working)
    return working, result


def _optimize_downstream(
    block: ItsPvBlock,
    child_level: ItsElectricalLevel,
    parent_level: ItsElectricalLevel,
    settings: ItsOptimizeSettings,
    candidates: list[tuple[float, float]],
    sx_mean: float,
    sy_mean: float,
) -> tuple[ItsPvBlock, HopPlan]:
    children = [i for i in instances_for_level(block, child_level) if isinstance(i, ItsPlacedItem)]
    parents = [i for i in instances_for_level(block, parent_level) if isinstance(i, ItsPlacedItem)]
    demands = _demands_for_items(block, children, sx_mean, sy_mean)
    cap_in, cap_i = _capacity_tuple(block, parents, None)
    n = len(demands)
    k_min = max(1, math.ceil(n / cap_in)) if n else 1
    k = max(k_min, len(parents) or k_min)
    initial = [
        Site(asset_anchor(item, block)[0], asset_anchor(item, block)[1], cap_in, cap_i)
        for item in (parents[:k] or [])
    ]
    while len(initial) < k and initial:
        initial.append(initial[len(initial) % len(initial)])
    search = locate_and_assign(
        demands,
        k,
        cap_in,
        cap_i,
        candidates=candidates,
        sx_mean=sx_mean,
        sy_mean=sy_mean,
        cable_per_m=settings.downstream_cable_cost_per_m,
        box_cost=settings.box_cost,
        seed=settings.seed + 97,
        initial=initial or None,
        geo=has_geo(block),
    )
    items = _resize_level_items(block, parent_level, k, search.sites, cap_in)
    working = block.model_copy(update={"items": items})
    real = [
        i
        for i in instances_for_level(working, parent_level)
        if isinstance(i, ItsPlacedItem)
    ]
    real = sorted(real, key=lambda item: (item.sort_order, item.name, item.id))
    ids = [item.id for item in real]
    plan = _plan_from_search(demands, search, ids)
    hop_map = {demands[i].id: ids[j] for i, j in search.assignment.items() if j < len(ids)}
    merged = _merge_parent_of(working, hop_map, {d.id for d in demands}, set(ids))
    working = set_parent_of(working, merged)
    kind = item_kind_for_level(parent_level)
    hier_update = {}
    if kind == "sectioning_box":
        hier_update["sectioning_box_count"] = k
    elif kind == "its":
        hier_update["its_count"] = k
    if hier_update:
        working = working.model_copy(update={"hierarchy": working.hierarchy.model_copy(update=hier_update)})
    return working, plan
