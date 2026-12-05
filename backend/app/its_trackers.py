"""Tracker-level grouping: one table cell or geo INSERT is one tracker.

Electrical source of truth stays parent_of (string → CB). These helpers keep
every string of a tracker together unless the connection grid splits them.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Literal, Optional

from app.geo import geo_axis_ends, geo_scale, has_geo
from app.its_design import (
    TABLE_CELL_H_PX,
    TABLE_CELL_W_PX,
    TABLE_INNER_H_PX,
    TABLE_INNER_W_PX,
    TABLE_PAD_PX,
    asset_anchor,
    capacity_of,
    children_of,
    first_spec,
    grid_tracker_id,
    items_of,
    lock_tracker_geometry,
    manhattan_m,
    parent_of_map,
    prepare_block,
    set_parent_of,
    string_current,
    table_scale_m_per_px,
    tracker_ends_for_string,
)
from app.models import ItsPlacedItem, ItsPvBlock, ItsString

DistributeMode = Literal["nearest", "balanced"]
DistributeScope = Literal["selected", "field", "block"]
DistributeTarget = Literal["selected", "all"]


@dataclass(frozen=True)
class TrackerUnit:
    id: str
    name: str
    field_id: str
    row: int
    col: int
    string_ids: tuple[str, ...]
    left: tuple[float, float]
    right: tuple[float, float]
    x0: float
    y0: float
    x1: float
    y1: float
    sx: float
    sy: float
    current: float
    rotation_deg: float = 0.0
    geo: bool = False

    @property
    def inputs(self) -> int:
        return len(self.string_ids)


def _spec_map(block: ItsPvBlock):
    return {spec.id: spec for spec in block.catalog}


def _string_index(string: ItsString) -> int:
    try:
        return int(string.id.rsplit("-s", 1)[-1])
    except ValueError:
        return 1


def _per_tracker(block: ItsPvBlock, table: ItsPlacedItem) -> int:
    specs = _spec_map(block)
    tracker = specs.get(table.spec_id or "") if table.spec_id else None
    if tracker is None:
        tracker = first_spec(block, "tracker")
    if tracker and tracker.strings_per_tracker and tracker.strings_per_tracker > 0:
        return tracker.strings_per_tracker
    return 1


def _scale_for_table(block: ItsPvBlock, table: Optional[ItsPlacedItem]) -> tuple[float, float]:
    specs = _spec_map(block)
    tracker = None
    if table and table.spec_id:
        tracker = specs.get(table.spec_id)
    if tracker is None:
        tracker = first_spec(block, "tracker")
    return table_scale_m_per_px(tracker, block)


def _cluster_axis(values: list[float], gap: float) -> list[int]:
    if not values:
        return []
    order = sorted(range(len(values)), key=lambda i: values[i])
    labels = [0] * len(values)
    cluster = 0
    prev = values[order[0]]
    for i in order:
        if values[i] - prev > gap:
            cluster += 1
        labels[i] = cluster
        prev = values[i]
    return labels


def list_trackers(block: ItsPvBlock) -> list[TrackerUnit]:
    """Individual trackers for grouping: geo INSERTs, else each table-field cell."""
    units: list[TrackerUnit] = []
    covered: set[str] = set()
    by_id = {s.id: s for s in block.strings}

    if has_geo(block) and block.geo_trackers:
        trackers = list(block.geo_trackers)
        widths = sorted(t.width_m for t in trackers) or [2.4]
        lengths = sorted(t.length_m for t in trackers) or [64.0]
        row_gap = max(1.0, widths[len(widths) // 2] * 1.5)
        col_gap = max(2.0, lengths[len(lengths) // 2] * 0.55)
        rows = _cluster_axis([t.y for t in trackers], row_gap)
        cols = _cluster_axis([t.x for t in trackers], col_gap)
        sx, sy = geo_scale()
        for index, geo in enumerate(trackers):
            sids = tuple(s.id for s in block.strings if s.table_id == geo.id)
            if not sids:
                continue
            covered.update(sids)
            left, right = geo_axis_ends(geo)
            current = sum(string_current(block, sid) for sid in sids)
            hl, hw = geo.length_m / 2.0, geo.width_m / 2.0
            units.append(
                TrackerUnit(
                    id=geo.id,
                    name=geo.type or geo.id,
                    field_id=geo.pv_block_id or block.id,
                    row=rows[index],
                    col=cols[index],
                    string_ids=sids,
                    left=left,
                    right=right,
                    x0=geo.x - hl,
                    y0=geo.y - hw,
                    x1=geo.x + hl,
                    y1=geo.y + hw,
                    sx=sx,
                    sy=sy,
                    current=current,
                    rotation_deg=geo.rotation_deg,
                    geo=True,
                )
            )
    else:
        strings_by_table: dict[str, list[ItsString]] = defaultdict(list)
        for string in block.strings:
            if string.table_id:
                strings_by_table[string.table_id].append(string)
        for table in items_of(block, "table"):
            per = _per_tracker(block, table)
            cols = max(1, table.tables_per_row)
            sx, sy = _scale_for_table(block, table)
            buckets: dict[tuple[int, int], list[ItsString]] = defaultdict(list)
            for string in strings_by_table.get(table.id, []):
                cell = max(0, (_string_index(string) - 1) // per)
                row, col = cell // cols, cell % cols
                buckets[(row, col)].append(string)
            for row in range(table.rows):
                for col in range(cols):
                    group = buckets.get((row, col), [])
                    if not group:
                        continue
                    group.sort(key=lambda s: (_string_index(s), s.id))
                    sids = tuple(s.id for s in group)
                    covered.update(sids)
                    sample = by_id[sids[0]]
                    left, right = tracker_ends_for_string(block, sample)
                    x0 = table.x + TABLE_PAD_PX + col * TABLE_CELL_W_PX
                    y0 = table.y + TABLE_PAD_PX + row * TABLE_CELL_H_PX
                    current = sum(string_current(block, sid) for sid in sids)
                    units.append(
                        TrackerUnit(
                            id=grid_tracker_id(table.id, row, col),
                            name=f"{table.name} · r{row + 1}c{col + 1}",
                            field_id=table.id,
                            row=row,
                            col=col,
                            string_ids=sids,
                            left=left,
                            right=right,
                            x0=x0,
                            y0=y0,
                            x1=x0 + TABLE_INNER_W_PX,
                            y1=y0 + TABLE_INNER_H_PX,
                            sx=sx,
                            sy=sy,
                            current=current,
                        )
                    )

    for string in block.strings:
        if string.id in covered:
            continue
        left, right = tracker_ends_for_string(block, string)
        sx, sy = _scale_for_table(
            block, next((item for item in items_of(block, "table") if item.id == string.table_id), None)
        )
        units.append(
            TrackerUnit(
                id=f"str:{string.id}",
                name=string.name,
                field_id=string.table_id or "_loose",
                row=0,
                col=len(units),
                string_ids=(string.id,),
                left=left,
                right=right,
                x0=left[0],
                y0=left[1] - 4,
                x1=right[0],
                y1=right[1] + 4,
                sx=sx,
                sy=sy,
                current=string_current(block, string.id),
            )
        )

    units.sort(key=lambda t: (t.field_id, t.row, t.col, t.id))
    posed: list[TrackerUnit] = []
    poses = block.tracker_poses or {}
    for unit in units:
        pose = poses.get(unit.id)
        if pose is None or unit.geo:
            posed.append(unit)
            continue
        w, h = unit.x1 - unit.x0, unit.y1 - unit.y0
        cx, cy = pose.x, pose.y
        dx, dy = cx - (unit.x0 + unit.x1) / 2.0, cy - (unit.y0 + unit.y1) / 2.0
        posed.append(
            TrackerUnit(
                id=unit.id,
                name=pose.name or unit.name,
                field_id=unit.field_id,
                row=unit.row,
                col=unit.col,
                string_ids=unit.string_ids,
                left=(unit.left[0] + dx, unit.left[1] + dy),
                right=(unit.right[0] + dx, unit.right[1] + dy),
                x0=cx - w / 2.0,
                y0=cy - h / 2.0,
                x1=cx + w / 2.0,
                y1=cy + h / 2.0,
                sx=unit.sx,
                sy=unit.sy,
                current=unit.current,
                rotation_deg=pose.rotation_deg,
                geo=unit.geo,
            )
        )
    return posed


def tracker_by_id(block: ItsPvBlock, tracker_id: str) -> Optional[TrackerUnit]:
    return next((t for t in list_trackers(block) if t.id == tracker_id), None)


def tracker_id_for_string(block: ItsPvBlock, string_id: str) -> Optional[str]:
    for unit in list_trackers(block):
        if string_id in unit.string_ids:
            return unit.id
    return None


def assigned_cb(block: ItsPvBlock, unit: TrackerUnit) -> Optional[str]:
    parents = {parent_of_map(block).get(sid) for sid in unit.string_ids}
    parents.discard(None)
    if len(parents) == 1:
        return next(iter(parents))  # type: ignore[arg-type]
    return None


def tracker_is_split(block: ItsPvBlock, unit: TrackerUnit) -> bool:
    parents = {parent_of_map(block).get(sid) for sid in unit.string_ids}
    parents.discard(None)
    return len(parents) > 1


def sweep_order(units: Iterable[TrackerUnit]) -> list[TrackerUnit]:
    return sorted(units, key=lambda t: (t.field_id, t.row, t.col, t.id))


def manhattan_to_cb(unit: TrackerUnit, box: ItsPlacedItem, block: ItsPvBlock) -> float:
    ax, ay = asset_anchor(box, block)
    d_left = manhattan_m(unit.left[0] - ax, unit.left[1] - ay, unit.sx, unit.sy)
    d_right = manhattan_m(unit.right[0] - ax, unit.right[1] - ay, unit.sx, unit.sy)
    return d_left if d_left <= d_right else d_right


def _cb_room(
    block: ItsPvBlock,
    box: ItsPlacedItem,
    extra_inputs: int,
    extra_current: float,
    used_inputs: dict[str, int],
    used_current: dict[str, float],
) -> bool:
    cap_in, cap_i = capacity_of(block, box)
    if cap_in is not None and used_inputs.get(box.id, 0) + extra_inputs > cap_in:
        return False
    if cap_i is not None and used_current.get(box.id, 0.0) + extra_current > cap_i + 1e-6:
        return False
    return True


def _seed_usage(block: ItsPvBlock, boxes: list[ItsPlacedItem], moving: set[str]) -> tuple[dict[str, int], dict[str, float]]:
    used_in: dict[str, int] = {b.id: 0 for b in boxes}
    used_i: dict[str, float] = {b.id: 0.0 for b in boxes}
    box_ids = set(used_in)
    parent_of = parent_of_map(block)
    string_ids = {s.id for s in block.strings}
    for child, parent in parent_of.items():
        if parent not in box_ids or child in moving or child not in string_ids:
            continue
        used_in[parent] += 1
        used_i[parent] += string_current(block, child)
    return used_in, used_i


def assign_trackers(
    block: ItsPvBlock,
    tracker_ids: list[str],
    parent_id: Optional[str],
    *,
    allow_over: bool = False,
) -> tuple[ItsPvBlock, Optional[str]]:
    """Assign every string of the given trackers to parent_id (or unassign)."""
    working = prepare_block(block)
    units = {t.id: t for t in list_trackers(working)}
    chosen = [units[tid] for tid in tracker_ids if tid in units]
    if not chosen:
        return working, "No trackers in the selection."
    string_ids = [sid for t in chosen for sid in t.string_ids]
    parent_of = dict(parent_of_map(working))
    if parent_id is None:
        for sid in string_ids:
            parent_of.pop(sid, None)
        return set_parent_of(working, parent_of), None
    box = next((item for item in working.items if item.id == parent_id), None)
    if box is None:
        return working, f"Unknown parent {parent_id}."
    moving = set(string_ids)
    used_in, used_i = _seed_usage(working, [box], moving)
    extra_in = len(string_ids)
    extra_i = sum(t.current for t in chosen)
    if not allow_over and not _cb_room(working, box, extra_in, extra_i, used_in, used_i):
        cap_in, cap_i = capacity_of(working, box)
        next_in = used_in.get(box.id, 0) + extra_in
        next_i = used_i.get(box.id, 0.0) + extra_i
        parts = []
        if cap_in is not None and next_in > cap_in:
            parts.append(f"{next_in}/{cap_in} inputs")
        if cap_i is not None and next_i > cap_i + 1e-6:
            parts.append(f"{next_i:.1f}/{cap_i:g} A")
        return working, f"{box.name} would exceed capacity ({', '.join(parts) or 'limit'})."
    for sid in string_ids:
        parent_of[sid] = parent_id
    return set_parent_of(working, parent_of), None


def _anti_interleave(
    ordered: list[TrackerUnit],
    assignment: dict[str, str],
    leftover: set[str],
    boxes: list[ItsPlacedItem],
    used_in: dict[str, int],
    used_i: dict[str, float],
    block: ItsPvBlock,
) -> None:
    by_id = {t.id: t for t in ordered}
    neighbor: dict[str, list[str]] = defaultdict(list)
    for t in ordered:
        for other in ordered:
            if other.field_id != t.field_id or other.id == t.id:
                continue
            if abs(other.row - t.row) + abs(other.col - t.col) == 1:
                neighbor[t.id].append(other.id)
    for t in ordered:
        if t.id in leftover:
            continue
        current = assignment.get(t.id)
        votes: dict[str, int] = defaultdict(int)
        for nid in neighbor[t.id]:
            cb = assignment.get(nid)
            if cb:
                votes[cb] += 1
        if len(votes) != 1:
            continue
        majority = next(iter(votes))
        if majority == current:
            continue
        box = next(b for b in boxes if b.id == majority)
        if not _cb_room(block, box, t.inputs, t.current, used_in, used_i):
            continue
        old = next(b for b in boxes if b.id == current)
        used_in[old.id] -= t.inputs
        used_i[old.id] -= t.current
        used_in[box.id] += t.inputs
        used_i[box.id] += t.current
        assignment[t.id] = majority
        _ = by_id


def contiguity_components(units: list[TrackerUnit], assignment: dict[str, str]) -> dict[tuple[str, str], int]:
    """4-connected components per (field, CB). Lower is more contiguous."""
    by_key: dict[tuple[str, str], list[TrackerUnit]] = defaultdict(list)
    for t in units:
        cb = assignment.get(t.id)
        if not cb:
            continue
        by_key[(t.field_id, cb)].append(t)
    out: dict[tuple[str, str], int] = {}
    for key, group in by_key.items():
        cells = {(u.row, u.col) for u in group}
        seen: set[tuple[int, int]] = set()
        components = 0
        for cell in cells:
            if cell in seen:
                continue
            components += 1
            stack = [cell]
            while stack:
                r, c = stack.pop()
                if (r, c) in seen:
                    continue
                seen.add((r, c))
                for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nxt = (r + dr, c + dc)
                    if nxt in cells:
                        stack.append(nxt)
        out[key] = components
    return out


def _apply_assignment(block: ItsPvBlock, units: list[TrackerUnit], assignment: dict[str, str]) -> ItsPvBlock:
    parent_of = dict(parent_of_map(block))
    moving = {sid for t in units if t.id in assignment for sid in t.string_ids}
    for sid in moving:
        parent_of.pop(sid, None)
    for t in units:
        parent = assignment.get(t.id)
        if not parent:
            continue
        for sid in t.string_ids:
            parent_of[sid] = parent
    return set_parent_of(block, parent_of)


def _select_units(
    units: list[TrackerUnit],
    scope: DistributeScope,
    tracker_ids: list[str],
    field_id: Optional[str],
) -> list[TrackerUnit]:
    if scope == "selected":
        wanted = set(tracker_ids)
        return [t for t in units if t.id in wanted]
    if scope == "field":
        fid = field_id
        if not fid and tracker_ids:
            hit = next((t for t in units if t.id == tracker_ids[0]), None)
            fid = hit.field_id if hit else None
        if not fid:
            return list(units)
        return [t for t in units if t.field_id == fid]
    return list(units)


def _select_boxes(block: ItsPvBlock, target: DistributeTarget, cb_ids: list[str]) -> list[ItsPlacedItem]:
    boxes = items_of(block, "string_box")
    if target == "selected" and cb_ids:
        wanted = set(cb_ids)
        picked = [b for b in boxes if b.id in wanted]
        return picked or boxes
    return boxes


def distribute_trackers(
    block: ItsPvBlock,
    *,
    mode: DistributeMode = "nearest",
    scope: DistributeScope = "block",
    tracker_ids: Optional[list[str]] = None,
    field_id: Optional[str] = None,
    target: DistributeTarget = "all",
    cb_ids: Optional[list[str]] = None,
) -> tuple[ItsPvBlock, dict]:
    working = prepare_block(block)
    units = list_trackers(working)
    chosen = sweep_order(_select_units(units, scope, tracker_ids or [], field_id))
    boxes = sorted(_select_boxes(working, target, cb_ids or []), key=lambda b: (b.y, b.x, b.name, b.id))
    if not chosen:
        return working, {
            "mode": mode,
            "leftovers": [],
            "leftover_strings": 0,
            "fills": [],
            "components": {},
            "message": "No trackers in scope.",
        }
    if not boxes:
        return working, {
            "mode": mode,
            "leftovers": [t.id for t in chosen],
            "leftover_strings": sum(t.inputs for t in chosen),
            "fills": [],
            "components": {},
            "message": "No combiner boxes in target.",
        }

    moving = {sid for t in chosen for sid in t.string_ids}
    used_in, used_i = _seed_usage(working, boxes, moving)
    assignment: dict[str, str] = {}
    leftover: list[str] = []

    if mode == "balanced":
        total = sum(t.inputs for t in chosen)
        k = len(boxes)
        base, extra = divmod(total, k)
        quotas: list[int] = []
        for index, box in enumerate(boxes):
            cap_in, cap_i = capacity_of(working, box)
            room_in = (cap_in - used_in[box.id]) if cap_in is not None else total
            room_i = (cap_i - used_i[box.id]) if cap_i is not None else float(total * 1e9)
            isc = max((t.current / t.inputs for t in chosen if t.inputs), default=0.0)
            by_current = int(room_i // isc) if isc > 0 else room_in
            want = base + (1 if index < extra else 0)
            quotas.append(max(0, min(want, room_in, by_current)))
        cursor = 0
        for box, quota in zip(boxes, quotas):
            acc = 0
            while cursor < len(chosen) and acc + chosen[cursor].inputs <= quota:
                t = chosen[cursor]
                if not _cb_room(working, box, t.inputs, t.current, used_in, used_i):
                    break
                assignment[t.id] = box.id
                used_in[box.id] += t.inputs
                used_i[box.id] += t.current
                acc += t.inputs
                cursor += 1
        for t in chosen[cursor:]:
            placed = False
            for box in boxes:
                if _cb_room(working, box, t.inputs, t.current, used_in, used_i):
                    assignment[t.id] = box.id
                    used_in[box.id] += t.inputs
                    used_i[box.id] += t.current
                    placed = True
                    break
            if not placed:
                leftover.append(t.id)
    else:
        prev_cb: Optional[str] = None
        for t in chosen:
            ranked = sorted(
                boxes,
                key=lambda box: (
                    manhattan_to_cb(t, box, working) * (1.0 if box.id != prev_cb else 0.88),
                    0 if box.id == prev_cb else 1,
                    box.name,
                    box.id,
                ),
            )
            placed = False
            for box in ranked:
                if _cb_room(working, box, t.inputs, t.current, used_in, used_i):
                    assignment[t.id] = box.id
                    used_in[box.id] += t.inputs
                    used_i[box.id] += t.current
                    prev_cb = box.id
                    placed = True
                    break
            if not placed:
                leftover.append(t.id)
                prev_cb = None
        _anti_interleave(chosen, assignment, set(leftover), boxes, used_in, used_i, working)

    leftover = sorted({tid for tid in leftover if tid not in assignment})
    working = lock_tracker_geometry(block, _apply_assignment(working, chosen, assignment))
    components = contiguity_components(chosen, assignment)
    string_ids = {s.id for s in working.strings}
    fills = []
    for box in boxes:
        kids = [c for c in children_of(working, box.id) if c in string_ids]
        cap_in, _cap_i = capacity_of(working, box)
        fills.append(
            {
                "id": box.id,
                "name": box.name,
                "used": len(kids),
                "capacity": cap_in,
                "current_a": round(sum(string_current(working, sid) for sid in kids), 3),
                "trackers": sum(1 for tid, cb in assignment.items() if cb == box.id),
            }
        )
    leftover_names = [next(t.name for t in chosen if t.id == tid) for tid in leftover]
    message = (
        f"Assigned {len(assignment)} tracker(s) ({sum(t.inputs for t in chosen if t.id in assignment)} strings)."
        if not leftover
        else (
            f"Assigned {len(assignment)} tracker(s); {len(leftover)} leftover "
            f"({sum(t.inputs for t in chosen if t.id in leftover)} strings) — capacity insufficient"
            + (f": {', '.join(leftover_names[:8])}" if leftover_names else ".")
        )
    )
    return working, {
        "mode": mode,
        "leftovers": leftover,
        "leftover_strings": sum(t.inputs for t in chosen if t.id in leftover),
        "fills": fills,
        "components": {f"{fid}|{cb}": n for (fid, cb), n in components.items()},
        "message": message,
        "assigned_trackers": len(assignment),
    }


def round_robin_trackers(block: ItsPvBlock) -> dict[str, str]:
    """String→CB map that keeps trackers whole, round-robin in sweep order."""
    units = sweep_order(list_trackers(block))
    boxes = items_of(block, "string_box")
    if not units or not boxes:
        return {}
    parent_of: dict[str, str] = {}
    for index, unit in enumerate(units):
        box = boxes[index % len(boxes)]
        for sid in unit.string_ids:
            parent_of[sid] = box.id
    return parent_of
