from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Iterable, Optional
from uuid import uuid4

from app.geo import geo_axis_ends, geo_asset_anchor, geo_scale, has_geo, strings_for_geo_tracker, tracker_by_id
from app.its_orient import ensure_north_cw_convention, ns_axis_warnings
from app.models import (
    ItsAssetSpec,
    ItsAssignments,
    ItsCapacityPatch,
    ItsDesign,
    ItsElectricalLevel,
    ItsHierarchy,
    ItsHierarchyLevel,
    ItsHierarchyMove,
    ItsHierarchyType,
    ItsItemKind,
    ItsLevelSummary,
    ItsPlacedItem,
    ItsPvBlock,
    ItsString,
    ItsValidation,
    ItsWarning,
    LayoutView,
)

HIERARCHY_TYPES: tuple[ItsHierarchyType, ...] = ("its", "string_box", "table", "string", "module")
DEFAULT_TYPE_PARENT: dict[ItsHierarchyType, Optional[ItsHierarchyType]] = {
    "its": None,
    "string_box": "its",
    "table": "string_box",
    "string": "table",
    "module": "string",
}

# Electrical stack: lowest (strings) first. Cable lengths use Manhattan distance
# in metres. Grid cells are N-S: inner rect maps table_width_m (X, E-W) ×
# table_length_m (Y, N-S). Rotation 0 = tracker axis N-S, degrees clockwise
# from north.
CABLE_METRIC = "manhattan"
TABLE_CELL_W_PX = 18.0
TABLE_CELL_H_PX = 28.0
TABLE_INNER_W_PX = 12.0
TABLE_INNER_H_PX = 22.0
TABLE_PAD_PX = 3.0


def grid_tracker_id(table_id: str, row: int, col: int) -> str:
    return f"{table_id}:r{row}c{col}"

LEVEL_KEY_STRING = "string"
LEVEL_KEY_CB = "combiner_box"
LEVEL_KEY_SB = "sectioning_box"
LEVEL_KEY_SKID = "skid"

DEFAULT_LEVEL_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("lvl-string", LEVEL_KEY_STRING, "String", "string"),
    ("lvl-cb", LEVEL_KEY_CB, "Combiner box (CB)", "string_box"),
    ("lvl-sb", LEVEL_KEY_SB, "Sectioning box (SB)", "sectioning_box"),
    ("lvl-skid", LEVEL_KEY_SKID, "Inverter/transformer skid", "its"),
)

KIND_TO_LEVEL_KEY = {
    "string": LEVEL_KEY_STRING,
    "string_box": LEVEL_KEY_CB,
    "sectioning_box": LEVEL_KEY_SB,
    "its": LEVEL_KEY_SKID,
}


def _spec_map(block: ItsPvBlock) -> dict[str, ItsAssetSpec]:
    return {spec.id: spec for spec in block.catalog}


def first_spec(block: ItsPvBlock, kind: str) -> Optional[ItsAssetSpec]:
    return next((spec for spec in block.catalog if spec.kind == kind), None)


def items_of(block: ItsPvBlock, kind: ItsItemKind | str) -> list[ItsPlacedItem]:
    return [item for item in block.items if item.kind == kind]


def strings_for_table(item: ItsPlacedItem, tracker: Optional[ItsAssetSpec]) -> int:
    per_tracker = 1
    if tracker and tracker.strings_per_tracker and tracker.strings_per_tracker > 0:
        per_tracker = tracker.strings_per_tracker
    return item.rows * item.tables_per_row * per_tracker


def string_id_for(table_id: str, index: int) -> str:
    return f"{table_id}-s{index:03d}"


def default_electrical_levels(*, include_sb: bool = True, sb_count: int = 0) -> list[ItsElectricalLevel]:
    levels: list[ItsElectricalLevel] = []
    for order, (lid, key, label, kind) in enumerate(DEFAULT_LEVEL_SPECS):
        enabled = True
        count = 0
        if key == LEVEL_KEY_SB:
            enabled = include_sb
            count = sb_count if include_sb else 0
        levels.append(
            ItsElectricalLevel(
                id=lid,
                key=key,
                label=label,
                order=order,
                enabled=enabled,
                item_kind=kind,
                count=count,
            )
        )
    return levels


def ensure_electrical_levels(block: ItsPvBlock) -> list[ItsElectricalLevel]:
    existing = list(block.hierarchy.electrical_levels or [])
    has_sb_items = any(item.kind == "sectioning_box" for item in block.items)
    if not existing:
        # Old plants: String → CB → skid (skip SB unless instances already exist).
        include_sb = has_sb_items
        sb_count = len(items_of(block, "sectioning_box"))
        levels = default_electrical_levels(include_sb=include_sb, sb_count=sb_count)
        for level in levels:
            if level.key == LEVEL_KEY_STRING:
                level.count = len(block.strings)
            elif level.key == LEVEL_KEY_CB:
                level.count = len(items_of(block, "string_box")) or block.hierarchy.string_box_count
            elif level.key == LEVEL_KEY_SKID:
                level.count = len(items_of(block, "its")) or block.hierarchy.its_count
        return levels

    by_id = {level.id: level for level in existing}
    by_key = {level.key: level for level in existing}
    next_levels: list[ItsElectricalLevel] = []
    used_ids: set[str] = set()
    for order, (lid, key, label, kind) in enumerate(DEFAULT_LEVEL_SPECS):
        found = by_id.get(lid) or by_key.get(key)
        if found:
            next_levels.append(found)
            used_ids.add(found.id)
            continue
        enabled = True
        if key == LEVEL_KEY_SB and not has_sb_items:
            enabled = False
        next_levels.append(
            ItsElectricalLevel(
                id=lid,
                key=key,
                label=label,
                order=order,
                enabled=enabled,
                item_kind=kind,
                count=0,
            )
        )
    extras = [level for level in existing if level.id not in used_ids]
    extras.sort(key=lambda level: (level.order, level.label))
    combined = [*next_levels, *extras]
    for index, level in enumerate(sorted(combined, key=lambda item: (item.order, item.label, item.id))):
        if level.order != index:
            combined = [
                item.model_copy(update={"order": i}) if item.id == level.id else item
                for i, item in enumerate(
                    sorted(combined, key=lambda entry: (entry.order, entry.label, entry.id))
                )
            ]
            break
    return sorted(combined, key=lambda level: (level.order, level.label, level.id))


def enabled_levels(block: ItsPvBlock) -> list[ItsElectricalLevel]:
    levels = ensure_electrical_levels(block)
    return [level for level in sorted(levels, key=lambda item: item.order) if level.enabled]


def connection_levels(block: ItsPvBlock) -> list[ItsElectricalLevel]:
    """Enabled levels that participate in parent mapping (skip empty hops)."""
    stack: list[ItsElectricalLevel] = []
    for level in enabled_levels(block):
        if is_string_level(level) or instances_for_level(block, level):
            stack.append(level)
    return stack


def next_level_up(block: ItsPvBlock, level: ItsElectricalLevel) -> Optional[ItsElectricalLevel]:
    stack = connection_levels(block)
    for index, current in enumerate(stack):
        if current.id == level.id:
            return stack[index + 1] if index + 1 < len(stack) else None
    return None


def level_by_id(block: ItsPvBlock, level_id: str) -> Optional[ItsElectricalLevel]:
    return next((level for level in ensure_electrical_levels(block) if level.id == level_id), None)


def level_by_key(block: ItsPvBlock, key: str) -> Optional[ItsElectricalLevel]:
    return next((level for level in ensure_electrical_levels(block) if level.key == key), None)


def is_string_level(level: ItsElectricalLevel) -> bool:
    return level.key == LEVEL_KEY_STRING or level.item_kind == "string"


def item_kind_for_level(level: ItsElectricalLevel) -> str:
    if level.item_kind:
        return level.item_kind
    return {
        LEVEL_KEY_STRING: "string",
        LEVEL_KEY_CB: "string_box",
        LEVEL_KEY_SB: "sectioning_box",
        LEVEL_KEY_SKID: "its",
    }.get(level.key, "node")


def instances_for_level(block: ItsPvBlock, level: ItsElectricalLevel) -> list[ItsPlacedItem] | list[ItsString]:
    if is_string_level(level):
        return list(block.strings)
    kind = item_kind_for_level(level)
    items = items_of(block, kind)
    if kind == "node":
        return [item for item in items if item.level_id == level.id]
    tagged = [item for item in items if item.level_id == level.id]
    if tagged:
        untagged = [item for item in items if not item.level_id]
        return [*tagged, *untagged] if untagged and not any(i.level_id for i in items if i.level_id != level.id) else tagged
    return [item for item in items if not item.level_id]


def instance_ids(block: ItsPvBlock, level: ItsElectricalLevel) -> set[str]:
    return {item.id for item in instances_for_level(block, level)}


def level_of_instance(block: ItsPvBlock, asset_id: str) -> Optional[ItsElectricalLevel]:
    for level in ensure_electrical_levels(block):
        if any(item.id == asset_id for item in instances_for_level(block, level)):
            return level
    return None


def all_instance_ids(block: ItsPvBlock) -> set[str]:
    ids = {item.id for item in block.items}
    ids.update(s.id for s in block.strings)
    return ids


def parent_of_map(block: ItsPvBlock) -> dict[str, str]:
    return dict(block.assignments.parent_of or {})


def set_parent_of(block: ItsPvBlock, parent_of: dict[str, str]) -> ItsPvBlock:
    valid = all_instance_ids(block)
    cleaned = {child: parent for child, parent in parent_of.items() if child in valid and parent in valid and child != parent}
    assignments = ItsAssignments(parent_of=cleaned)
    mirrored = mirror_legacy_assignments(block.model_copy(update={"assignments": assignments}))
    return recompute_string_starts(mirrored)


def mirror_legacy_assignments(block: ItsPvBlock) -> ItsPvBlock:
    """Keep string_to_box / box_to_its in sync for old files and tests."""
    parent_of = dict(block.assignments.parent_of or {})
    if not parent_of:
        parent_of = {**block.assignments.string_to_box, **block.assignments.box_to_its}
    string_ids = {s.id for s in block.strings}
    box_ids = {item.id for item in items_of(block, "string_box")}
    its_ids = {item.id for item in items_of(block, "its")}
    sb_ids = {item.id for item in items_of(block, "sectioning_box")}

    string_to_box: dict[str, str] = {}
    for sid in string_ids:
        cursor = parent_of.get(sid)
        seen: set[str] = set()
        while cursor and cursor not in seen:
            seen.add(cursor)
            if cursor in box_ids:
                string_to_box[sid] = cursor
                break
            cursor = parent_of.get(cursor)

    box_to_its: dict[str, str] = {}
    for bid in box_ids:
        cursor = parent_of.get(bid)
        seen = set()
        while cursor and cursor not in seen:
            seen.add(cursor)
            if cursor in its_ids:
                box_to_its[bid] = cursor
                break
            if cursor in sb_ids:
                cursor = parent_of.get(cursor)
                continue
            cursor = parent_of.get(cursor)

    return block.model_copy(
        update={"assignments": ItsAssignments(parent_of=parent_of, string_to_box=string_to_box, box_to_its=box_to_its)}
    )


def tracker_geometry_bytes(block: ItsPvBlock) -> bytes:
    """Canonical dump of grid table fields and DXF geo_trackers (not string starts or boxes)."""
    tables = [
        {
            "id": item.id,
            "name": item.name,
            "kind": item.kind,
            "spec_id": item.spec_id,
            "x": item.x,
            "y": item.y,
            "rows": item.rows,
            "tables_per_row": item.tables_per_row,
        }
        for item in sorted((i for i in block.items if i.kind == "table"), key=lambda i: i.id)
    ]
    geos = [tracker.model_dump(mode="json") for tracker in sorted(block.geo_trackers, key=lambda t: t.id)]
    poses = {
        key: pose.model_dump(mode="json")
        for key, pose in sorted((block.tracker_poses or {}).items())
    }
    payload = {"tables": tables, "geo_trackers": geos, "tracker_poses": poses}
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def lock_tracker_geometry(original: ItsPvBlock, proposed: ItsPvBlock) -> ItsPvBlock:
    """Keep table fields and geo_trackers from original; proposed may only change boxes/assignments.

    Optimize and Distribute may move combiner (and next-level) boxes and rewrite parent_of.
    Tracker position, rotation, and geometry are never taken from a proposed payload.
    """
    tables = [item.model_copy() for item in original.items if item.kind == "table"]
    rest = [item for item in proposed.items if item.kind != "table"]
    return proposed.model_copy(
        update={
            "items": [*tables, *rest],
            "geo_trackers": [tracker.model_copy() for tracker in original.geo_trackers],
            "tracker_poses": {k: v.model_copy() for k, v in (original.tracker_poses or {}).items()},
        }
    )


def prepare_block(block: ItsPvBlock) -> ItsPvBlock:
    hier = block.hierarchy.model_copy(
        update={
            "levels": ensure_levels(block.hierarchy.levels),
            "electrical_levels": ensure_electrical_levels(block),
        }
    )
    working = block.model_copy(update={"hierarchy": hier})
    working = ensure_north_cw_convention(working)
    working = mirror_legacy_assignments(working)
    return recompute_string_starts(working)


def prepare_design(design: ItsDesign) -> ItsDesign:
    return ItsDesign(blocks=[prepare_block(block) for block in design.blocks])


def sync_strings_from_tables(block: ItsPvBlock) -> ItsPvBlock:
    """Rebuild string instances from table geometry (or geo trackers). IDs are stable per host index."""
    specs = _spec_map(block)
    string_spec = first_spec(block, "string")
    existing = {s.id: s for s in block.strings}
    next_strings: list[ItsString] = []
    valid_ids: set[str] = set()

    if has_geo(block):
        for tracker in block.geo_trackers:
            count = strings_for_geo_tracker(tracker)
            label = tracker.type or tracker.id
            for index in range(1, count + 1):
                sid = string_id_for(tracker.id, index)
                valid_ids.add(sid)
                prev = existing.get(sid)
                next_strings.append(
                    ItsString(
                        id=sid,
                        name=prev.name if prev else f"{label} · S{index:02d}",
                        table_id=tracker.id,
                        spec_id=prev.spec_id if prev and prev.spec_id else (string_spec.id if string_spec else None),
                        start_x=prev.start_x if prev else None,
                        start_y=prev.start_y if prev else None,
                        cable_length_m=prev.cable_length_m if prev else None,
                    )
                )
    else:
        for table in items_of(block, "table"):
            tracker = specs.get(table.spec_id or "") if table.spec_id else first_spec(block, "tracker")
            count = strings_for_table(table, tracker)
            for index in range(1, count + 1):
                sid = string_id_for(table.id, index)
                valid_ids.add(sid)
                prev = existing.get(sid)
                next_strings.append(
                    ItsString(
                        id=sid,
                        name=prev.name if prev else f"{table.name} · S{index:02d}",
                        table_id=table.id,
                        spec_id=prev.spec_id if prev and prev.spec_id else (string_spec.id if string_spec else None),
                        start_x=prev.start_x if prev else None,
                        start_y=prev.start_y if prev else None,
                        cable_length_m=prev.cable_length_m if prev else None,
                    )
                )

    for string in block.strings:
        if string.id in valid_ids:
            continue
        if string.table_id:
            continue
        next_strings.append(string)
        valid_ids.add(string.id)

    asset_ids = {item.id for item in block.items} | valid_ids
    parent_of = {
        child: parent
        for child, parent in parent_of_map(block).items()
        if child in asset_ids and parent in asset_ids
    }
    working = block.model_copy(update={"strings": next_strings, "assignments": ItsAssignments(parent_of=parent_of)})
    return prepare_block(working)


def pack_grid(count: int, prefer: int = 8) -> tuple[int, int]:
    if count <= 0:
        return 1, 1
    if count <= prefer:
        return 1, count
    for tpr in range(prefer, 0, -1):
        if count % tpr == 0:
            return count // tpr, tpr
    return count, 1


def infer_hierarchy(block: ItsPvBlock) -> ItsHierarchy:
    tables = items_of(block, "table")
    boxes = items_of(block, "string_box")
    sbs = items_of(block, "sectioning_box")
    skids = items_of(block, "its")
    tracker = first_spec(block, "tracker")
    string = first_spec(block, "string")
    if has_geo(block):
        table_count = len(block.geo_trackers)
    else:
        table_count = sum(table.rows * table.tables_per_row for table in tables)
    strings_per = 1
    if tracker and tracker.strings_per_tracker and tracker.strings_per_tracker > 0:
        strings_per = tracker.strings_per_tracker
    modules = 28
    if string and string.modules_in_series and string.modules_in_series > 0:
        modules = string.modules_in_series
    existing = block.hierarchy
    electrical = ensure_electrical_levels(block)
    for level in electrical:
        if level.key == LEVEL_KEY_STRING:
            level.count = len(block.strings) or level.count
        elif level.key == LEVEL_KEY_CB:
            level.count = len(boxes) or existing.string_box_count
        elif level.key == LEVEL_KEY_SB:
            level.count = len(sbs) or existing.sectioning_box_count
        elif level.key == LEVEL_KEY_SKID:
            level.count = len(skids) or existing.its_count
    return ItsHierarchy(
        modules_per_string=modules,
        strings_per_table=strings_per,
        table_count=table_count or existing.table_count,
        string_box_count=len(boxes) or existing.string_box_count,
        sectioning_box_count=len(sbs) or existing.sectioning_box_count,
        its_count=len(skids) or existing.its_count,
        auto_assign=existing.auto_assign,
        levels=ensure_levels(existing.levels),
        electrical_levels=electrical,
    )


def _resize_items(
    existing: list[ItsPlacedItem],
    kind: ItsItemKind,
    count: int,
    spec_id: Optional[str],
    prefix: str,
    label: str,
    base_x: float,
    base_y: float,
    dx: float = 80,
    dy: float = 56,
    level_id: Optional[str] = None,
) -> list[ItsPlacedItem]:
    kept = sorted(
        [item for item in existing if item.kind == kind],
        key=lambda item: (item.sort_order, item.name, item.id),
    )
    next_items: list[ItsPlacedItem] = []
    for index in range(count):
        if index < len(kept):
            item = kept[index]
            next_items.append(
                item.model_copy(
                    update={
                        "spec_id": spec_id or item.spec_id,
                        "sort_order": item.sort_order or index,
                        "level_id": level_id or item.level_id,
                    }
                )
            )
            continue
        col = index % 4
        row = index // 4
        next_items.append(
            ItsPlacedItem(
                id=f"{prefix}-{index + 1:03d}",
                name=f"{label} {index + 1:02d}",
                kind=kind,
                spec_id=spec_id,
                x=base_x + col * dx,
                y=base_y + row * dy,
                sort_order=index,
                level_id=level_id,
            )
        )
    return next_items


def _count_for_level(hier: ItsHierarchy, level: ItsElectricalLevel) -> int:
    if level.count > 0:
        return level.count
    if level.key == LEVEL_KEY_CB:
        return hier.string_box_count
    if level.key == LEVEL_KEY_SB:
        return hier.sectioning_box_count
    if level.key == LEVEL_KEY_SKID:
        return hier.its_count
    return level.count


def apply_hierarchy(block: ItsPvBlock, hierarchy: Optional[ItsHierarchy] = None) -> ItsPvBlock:
    """Build tables / boxes / ITS / strings from hierarchy counts. Specs stay in the catalog."""
    incoming = hierarchy or block.hierarchy
    type_levels = incoming.levels or block.hierarchy.levels
    if incoming.electrical_levels:
        electrical = list(incoming.electrical_levels)
    else:
        electrical = [level.model_copy() for level in ensure_electrical_levels(block)]
        next_electrical = []
        for level in electrical:
            if level.key == LEVEL_KEY_CB:
                next_electrical.append(level.model_copy(update={"count": incoming.string_box_count}))
            elif level.key == LEVEL_KEY_SKID:
                next_electrical.append(level.model_copy(update={"count": incoming.its_count}))
            elif level.key == LEVEL_KEY_SB and incoming.sectioning_box_count:
                next_electrical.append(level.model_copy(update={"count": incoming.sectioning_box_count}))
            else:
                next_electrical.append(level)
        electrical = next_electrical
    hier = incoming.model_copy(
        update={
            "levels": ensure_levels(type_levels),
            "electrical_levels": electrical or default_electrical_levels(include_sb=True),
        }
    )
    for level in hier.electrical_levels:
        if level.key == LEVEL_KEY_CB:
            hier.string_box_count = _count_for_level(hier, level)
        elif level.key == LEVEL_KEY_SB:
            hier.sectioning_box_count = _count_for_level(hier, level)
        elif level.key == LEVEL_KEY_SKID:
            hier.its_count = _count_for_level(hier, level)

    catalog = list(block.catalog)
    string_spec = first_spec(block, "string")
    tracker_spec = first_spec(block, "tracker")
    box_spec = first_spec(block, "string_box")
    sb_spec = first_spec(block, "sectioning_box")
    its_spec = first_spec(block, "its")

    if string_spec:
        catalog = [
            spec.model_copy(update={"modules_in_series": hier.modules_per_string})
            if spec.id == string_spec.id
            else spec
            for spec in catalog
        ]
    if tracker_spec:
        catalog = [
            spec.model_copy(update={"strings_per_tracker": hier.strings_per_table})
            if spec.id == tracker_spec.id
            else spec
            for spec in catalog
        ]

    working = block.model_copy(update={"catalog": catalog, "hierarchy": hier})
    tracker_spec = first_spec(working, "tracker")
    box_spec = first_spec(working, "string_box")
    sb_spec = first_spec(working, "sectioning_box")
    its_spec = first_spec(working, "its")

    rows, tpr = pack_grid(max(hier.table_count, 0))
    tables: list[ItsPlacedItem] = []
    keep_geo_tables = has_geo(block)
    if keep_geo_tables:
        tables = [item for item in block.items if item.kind == "table"]
    elif hier.table_count > 0:
        existing_tables = items_of(block, "table")
        first = existing_tables[0] if existing_tables else None
        tables = [
            ItsPlacedItem(
                id=first.id if first else "hier-tbl-001",
                name=first.name if first else "Table field",
                kind="table",
                spec_id=tracker_spec.id if tracker_spec else (first.spec_id if first else None),
                x=first.x if first else 48,
                y=first.y if first else 48,
                rows=rows,
                tables_per_row=tpr,
                sort_order=first.sort_order if first else 0,
            )
        ]

    electrical_items: list[ItsPlacedItem] = []
    layout_slots = {
        "string_box": (420, 56, 80, 56, "hier-sb", "CB"),
        "sectioning_box": (520, 64, 90, 60, "hier-sec", "SB"),
        "its": (640, 80, 100, 70, "hier-its", "ITS"),
        "node": (360, 200, 80, 56, "hier-node", "Node"),
    }
    for level in sorted(hier.electrical_levels, key=lambda item: item.order):
        if is_string_level(level) or not level.enabled:
            continue
        kind = item_kind_for_level(level)
        if kind not in ("string_box", "sectioning_box", "its", "node"):
            continue
        count = _count_for_level(hier, level)
        spec = first_spec(working, kind if kind != "node" else "string_box")
        if kind == "string_box":
            spec = box_spec
        elif kind == "sectioning_box":
            spec = sb_spec
        elif kind == "its":
            spec = its_spec
        base_x, base_y, dx, dy, prefix, default_label = layout_slots.get(kind, layout_slots["node"])
        label = level.label.split("(")[0].strip() or default_label
        prefix = f"{prefix}-{level.id[:6]}"
        existing = [
            item
            for item in block.items
            if item.kind == kind and (not item.level_id or item.level_id == level.id)
        ]
        electrical_items.extend(
            _resize_items(
                existing,
                kind,  # type: ignore[arg-type]
                count,
                spec.id if spec else None,
                prefix,
                label,
                base_x,
                base_y,
                dx,
                dy,
                level_id=level.id,
            )
        )

    next_block = sync_strings_from_tables(
        working.model_copy(update={"items": [*tables, *electrical_items]})
    )
    if hier.auto_assign:
        next_block = round_robin_assign(next_block)
    return next_block


def round_robin_assign(block: ItsPvBlock) -> ItsPvBlock:
    from app.its_trackers import distribute_trackers

    parent_of = dict(parent_of_map(block))
    stack = connection_levels(block)
    working = block
    for index, level in enumerate(stack[:-1]):
        parent_level = stack[index + 1]
        children = list(instances_for_level(working, level))
        parents = list(instances_for_level(working, parent_level))
        if not children or not parents:
            continue
        if is_string_level(level) and any(p.kind == "string_box" for p in parents if hasattr(p, "kind")):
            working, _report = distribute_trackers(working, mode="balanced", scope="block", target="all")
            parent_of = dict(parent_of_map(working))
            continue
        for child_index, child in enumerate(children):
            parent_of[child.id] = parents[child_index % len(parents)].id
        working = set_parent_of(working, parent_of)
    return set_parent_of(working, parent_of)


class HierarchyMoveError(ValueError):
    """Invalid type-hierarchy drag: message is safe to show in the UI."""


def default_levels() -> list[ItsHierarchyLevel]:
    return [
        ItsHierarchyLevel(kind=kind, parent_kind=parent, order=0)
        for kind, parent in DEFAULT_TYPE_PARENT.items()
    ]


def ensure_levels(levels: Optional[list[ItsHierarchyLevel]]) -> list[ItsHierarchyLevel]:
    by_kind = {level.kind: level for level in (levels or [])}
    next_levels: list[ItsHierarchyLevel] = []
    for kind in HIERARCHY_TYPES:
        existing = by_kind.get(kind)
        if existing:
            next_levels.append(existing)
            continue
        next_levels.append(ItsHierarchyLevel(kind=kind, parent_kind=DEFAULT_TYPE_PARENT[kind], order=0))
    return next_levels


def _parent_map(levels: list[ItsHierarchyLevel]) -> dict[ItsHierarchyType, Optional[ItsHierarchyType]]:
    return {level.kind: level.parent_kind for level in ensure_levels(levels)}


def validate_hierarchy_move(block: ItsPvBlock, move: ItsHierarchyMove) -> Optional[str]:
    """Return a short rejection reason, or None if the type move is allowed."""
    if move.kind not in HIERARCHY_TYPES:
        return "Unknown asset type."
    if move.parent_kind == move.kind:
        return "A type cannot sit under itself."
    if move.parent_kind is not None and move.parent_kind not in HIERARCHY_TYPES:
        return "Unknown parent type."
    parents = _parent_map(block.hierarchy.levels)
    cursor = move.parent_kind
    seen: set[ItsHierarchyType] = set()
    while cursor:
        if cursor == move.kind:
            return "That nest would create a cycle."
        if cursor in seen:
            return "That nest would create a cycle."
        seen.add(cursor)
        cursor = parents.get(cursor)
    return None


def move_hierarchy_node(block: ItsPvBlock, move: ItsHierarchyMove) -> ItsPvBlock:
    """Reorder / re-nest asset TYPES only. Instances and grouping assignments stay put."""
    reason = validate_hierarchy_move(block, move)
    if reason:
        raise HierarchyMoveError(reason)

    levels = ensure_levels(block.hierarchy.levels)
    siblings = sorted(
        [level for level in levels if level.parent_kind == move.parent_kind and level.kind != move.kind],
        key=lambda level: (level.order, level.kind),
    )
    index = len(siblings) if move.index is None else max(0, min(move.index, len(siblings)))
    ordered_kinds = [level.kind for level in siblings]
    ordered_kinds.insert(index, move.kind)
    order = {kind: i for i, kind in enumerate(ordered_kinds)}
    next_levels = [
        level.model_copy(
            update={
                "parent_kind": move.parent_kind if level.kind == move.kind else level.parent_kind,
                "order": order[level.kind] if level.kind in order else level.order,
            }
        )
        for level in levels
    ]
    hier = block.hierarchy.model_copy(update={"levels": next_levels})
    return block.model_copy(update={"hierarchy": hier})


def set_electrical_levels(block: ItsPvBlock, levels: list[ItsElectricalLevel]) -> ItsPvBlock:
    """Replace electrical levels; reparent children of skipped levels to the next enabled parent."""
    ordered = [
        level.model_copy(update={"order": index})
        for index, level in enumerate(sorted(levels, key=lambda item: (item.order, item.label, item.id)))
    ]
    ids = [level.id for level in ordered]
    if len(set(ids)) != len(ids):
        raise HierarchyMoveError("Electrical level ids must be unique.")
    keys_enabled = [level.key for level in ordered if level.enabled]
    if keys_enabled.count(LEVEL_KEY_STRING) > 1:
        raise HierarchyMoveError("Only one string level can be enabled.")

    previous = ensure_electrical_levels(block)
    prev_by_id = {level.id: level for level in previous}
    skipped = [
        prev
        for prev in previous
        if prev.enabled and any(nxt.id == prev.id and not nxt.enabled for nxt in ordered)
    ]

    hier = block.hierarchy.model_copy(update={"electrical_levels": ordered})
    working = block.model_copy(update={"hierarchy": hier})
    parent_of = dict(parent_of_map(working))

    enabled = [level for level in ordered if level.enabled]
    enabled.sort(key=lambda item: item.order)
    for skipped_level in skipped:
        kids = instance_ids(working, skipped_level)
        # Point former children at the skipped node's parent (next remaining level).
        for child, parent in list(parent_of.items()):
            if parent in kids:
                # If the skipped instance had a parent, use it; else drop.
                grand = parent_of.get(parent)
                if grand:
                    parent_of[child] = grand
                else:
                    parent_of.pop(child, None)
        for kid in kids:
            parent_of.pop(kid, None)

    # Newly enabled empty custom levels keep zero instances until Quantities apply.
    working = set_parent_of(working, parent_of)
    # Keep type order intact.
    _ = prev_by_id
    return working


def add_electrical_level(block: ItsPvBlock, label: str, after_id: Optional[str] = None) -> ItsPvBlock:
    levels = ensure_electrical_levels(block)
    new_id = f"lvl-{uuid4().hex[:8]}"
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in label).strip("-") or "custom"
    insert_at = len(levels)
    if after_id:
        for index, level in enumerate(levels):
            if level.id == after_id:
                insert_at = index + 1
                break
    new_level = ItsElectricalLevel(
        id=new_id,
        key=f"custom-{slug}",
        label=label.strip() or "Custom level",
        order=insert_at,
        enabled=True,
        item_kind="node",
        count=0,
    )
    next_levels = list(levels)
    next_levels.insert(insert_at, new_level)
    for index, level in enumerate(next_levels):
        next_levels[index] = level.model_copy(update={"order": index})
    return set_electrical_levels(block, next_levels)


def module_isc(block: ItsPvBlock, string: ItsString) -> float:
    specs = _spec_map(block)
    string_spec = specs.get(string.spec_id or "") if string.spec_id else first_spec(block, "string")
    module = None
    if string_spec and string_spec.module_spec_id:
        module = specs.get(string_spec.module_spec_id)
    if module is None:
        module = first_spec(block, "module")
    if module and module.isc_a and module.isc_a > 0:
        return float(module.isc_a)
    return 0.0


def capacity_of(block: ItsPvBlock, item: ItsPlacedItem) -> tuple[Optional[int], Optional[float]]:
    spec = _spec_map(block).get(item.spec_id or "") if item.spec_id else None
    inputs = item.max_inputs if item.max_inputs is not None else (spec.inputs if spec else None)
    current = item.max_current_a if item.max_current_a is not None else (spec.max_current_a if spec else None)
    return inputs, current


def string_current(block: ItsPvBlock, string_id: str) -> float:
    string = next((s for s in block.strings if s.id == string_id), None)
    if not string:
        return 0.0
    return module_isc(block, string)


def subtree_current(block: ItsPvBlock, asset_id: str, visiting: Optional[set[str]] = None) -> float:
    visiting = visiting if visiting is not None else set()
    if asset_id in visiting:
        return 0.0
    visiting.add(asset_id)
    if any(s.id == asset_id for s in block.strings):
        return string_current(block, asset_id)
    total = 0.0
    for child, parent in parent_of_map(block).items():
        if parent == asset_id:
            total += subtree_current(block, child, visiting)
    return total


def children_of(block: ItsPvBlock, parent_id: str) -> list[str]:
    return [child for child, parent in parent_of_map(block).items() if parent == parent_id]


def find_cycles(parent_of: dict[str, str]) -> list[list[str]]:
    cycles: list[list[str]] = []
    seen: set[str] = set()
    for start in parent_of:
        if start in seen:
            continue
        path: list[str] = []
        cursor: Optional[str] = start
        local: set[str] = set()
        while cursor:
            if cursor in local:
                loop = path[path.index(cursor) :] + [cursor]
                cycles.append(loop)
                break
            if cursor in seen:
                break
            local.add(cursor)
            path.append(cursor)
            cursor = parent_of.get(cursor)
        seen.update(local)
    return cycles


def validate_block(block: ItsPvBlock) -> ItsValidation:
    block = prepare_block(block)
    specs = _spec_map(block)
    tables = items_of(block, "table")
    boxes = items_of(block, "string_box")
    skids = items_of(block, "its")
    string_ids = {s.id for s in block.strings}
    parent_of = parent_of_map(block)
    warnings: list[ItsWarning] = []
    valid_ids = all_instance_ids(block)

    for child, parent in parent_of.items():
        if child not in valid_ids:
            warnings.append(
                ItsWarning(code="unknown_child", level="warn", message=f"Assignment references missing child {child}.")
            )
        if parent not in valid_ids:
            warnings.append(
                ItsWarning(
                    code="unknown_parent",
                    level="fail",
                    message=f"{child} is assigned to missing parent {parent}.",
                    asset_id=child,
                )
            )

    cycles = find_cycles(parent_of)
    if cycles:
        warnings.append(
            ItsWarning(
                code="cycle",
                level="fail",
                message=f"{len(cycles)} assignment cycle(s) detected.",
            )
        )

    summaries: list[ItsLevelSummary] = []
    stack = connection_levels(block)
    enabled = enabled_levels(block)
    assigned_strings = 0
    orphan_strings = 0
    orphan_boxes = 0
    overloaded_boxes = 0
    overloaded_current = 0
    missing_levels = 0

    for index, level in enumerate(stack):
        instances = list(instances_for_level(block, level))
        parent_level = stack[index + 1] if index + 1 < len(stack) else None
        parent_ids = instance_ids(block, parent_level) if parent_level else set()
        assigned = 0
        orphans = 0
        if parent_level:
            for inst in instances:
                parent = parent_of.get(inst.id)
                if parent and parent in parent_ids:
                    assigned += 1
                else:
                    orphans += 1
        overloaded = 0
        if not is_string_level(level):
            for inst in instances:
                if not isinstance(inst, ItsPlacedItem):
                    continue
                used_inputs = len(children_of(block, inst.id))
                used_current = subtree_current(block, inst.id)
                cap_in, cap_i = capacity_of(block, inst)
                over_in = cap_in is not None and used_inputs > cap_in
                over_i = cap_i is not None and used_current > cap_i + 1e-6
                if over_in or over_i:
                    overloaded += 1
                    if over_in:
                        overloaded_boxes += 1 if level.key == LEVEL_KEY_CB else 0
                        warnings.append(
                            ItsWarning(
                                code="box_overload" if level.key == LEVEL_KEY_CB else "input_overload",
                                level="fail",
                                message=f"{inst.name} has {used_inputs} inputs on {cap_in} max.",
                                asset_id=inst.id,
                                level_id=level.id,
                            )
                        )
                    if over_i:
                        overloaded_current += 1
                        warnings.append(
                            ItsWarning(
                                code="current_overload",
                                level="fail",
                                message=f"{inst.name} carries {used_current:.1f} A on {cap_i:.0f} A max.",
                                asset_id=inst.id,
                                level_id=level.id,
                            )
                        )
        summaries.append(
            ItsLevelSummary(
                level_id=level.id,
                key=level.key,
                label=level.label,
                enabled=True,
                instance_count=len(instances),
                assigned=assigned,
                orphans=orphans,
                overloaded=overloaded,
            )
        )
        if is_string_level(level):
            assigned_strings = assigned
            orphan_strings = orphans
            if orphans:
                preview_ids = [inst.id for inst in instances if parent_of.get(inst.id) not in parent_ids][:6]
                extra = f" (+{orphans - 6} more)" if orphans > 6 else ""
                warnings.append(
                    ItsWarning(
                        code="orphan_strings",
                        level="warn",
                        message=f"{orphans} string(s) are not assigned to {parent_level.label if parent_level else 'a parent'}: {', '.join(preview_ids)}{extra}.",
                        level_id=level.id,
                    )
                )
        elif level.key == LEVEL_KEY_CB and parent_level:
            orphan_boxes = orphans
            if orphans:
                names = ", ".join(inst.name for inst in instances if parent_of.get(inst.id) not in parent_ids)
                warnings.append(
                    ItsWarning(
                        code="orphan_boxes",
                        level="warn",
                        message=f"{orphans} combiner box(es) are not assigned to {parent_level.label}: {names}.",
                        level_id=level.id,
                    )
                )
        elif parent_level and orphans:
            warnings.append(
                ItsWarning(
                    code="orphans",
                    level="warn",
                    message=f"{orphans} {level.label} instance(s) have no {parent_level.label} parent.",
                    level_id=level.id,
                )
            )

    for level in enabled:
        if is_string_level(level):
            continue
        if not instances_for_level(block, level):
            missing_levels += 1
            warnings.append(
                ItsWarning(
                    code="missing_level",
                    level="warn",
                    message=f"Level “{level.label}” is enabled but has no instances.",
                    level_id=level.id,
                )
            )

    if not skids and any(level.key == LEVEL_KEY_SKID and level.enabled for level in enabled):
        warnings.append(ItsWarning(code="no_its", level="warn", message="No ITS/skid is placed in this PV block."))
    if not boxes and any(level.key == LEVEL_KEY_CB and level.enabled for level in stack):
        warnings.append(
            ItsWarning(code="no_boxes", level="warn", message="No combiner boxes are placed in this PV block.")
        )
    if not block.strings:
        warnings.append(
            ItsWarning(code="no_strings", level="info", message="No strings yet. Add tables or generate strings.")
        )

    # Legacy unknown_string / unknown_box codes for old assignment maps.
    for sid, bid in block.assignments.string_to_box.items():
        if sid not in string_ids:
            warnings.append(
                ItsWarning(code="unknown_string", level="warn", message=f"Assignment references missing string {sid}.")
            )
        if bid not in {b.id for b in boxes}:
            warnings.append(
                ItsWarning(
                    code="unknown_box",
                    level="fail",
                    message=f"String {sid} is assigned to missing string box {bid}.",
                )
            )

    _ = specs
    return ItsValidation(
        block_id=block.id,
        table_count=len(tables),
        string_count=len(block.strings),
        string_box_count=len(boxes),
        its_count=len(skids),
        assigned_strings=assigned_strings,
        orphan_strings=orphan_strings,
        orphan_boxes=orphan_boxes,
        overloaded_boxes=overloaded_boxes,
        overloaded_current=overloaded_current,
        cycles=len(cycles),
        missing_levels=missing_levels,
        levels=summaries,
        warnings=warnings + ns_axis_warnings(block),
    )


def table_scale_m_per_px(tracker: Optional[ItsAssetSpec], block: Optional[ItsPvBlock] = None) -> tuple[float, float]:
    if block is not None and has_geo(block):
        return geo_scale()
    length_m = tracker.table_length_m if tracker and tracker.table_length_m and tracker.table_length_m > 0 else 64.0
    width_m = tracker.table_width_m if tracker and tracker.table_width_m and tracker.table_width_m > 0 else 2.4
    # X = tracker width (E-W), Y = tracker length (N-S).
    return width_m / TABLE_INNER_W_PX, length_m / TABLE_INNER_H_PX


def tracker_ends_for_string(block: ItsPvBlock, string: ItsString) -> tuple[tuple[float, float], tuple[float, float]]:
    """Return (left, right) module-end points of the tracker that hosts this string."""
    geo = tracker_by_id(block, string.table_id)
    if geo is not None:
        return geo_axis_ends(geo)
    table = next((item for item in items_of(block, "table") if item.id == string.table_id), None)
    if table is None:
        return (80.0, 80.0), (102.0, 80.0)
    specs = _spec_map(block)
    tracker = specs.get(table.spec_id or "") if table.spec_id else first_spec(block, "tracker")
    per = 1
    if tracker and tracker.strings_per_tracker and tracker.strings_per_tracker > 0:
        per = tracker.strings_per_tracker
    try:
        index = int(string.id.rsplit("-s", 1)[-1])
    except ValueError:
        index = 1
    cell_index = max(0, (index - 1) // per)
    cols = max(1, table.tables_per_row)
    row = cell_index // cols
    col = cell_index % cols
    cx = table.x + TABLE_PAD_PX + col * TABLE_CELL_W_PX + TABLE_INNER_W_PX / 2.0
    cy = table.y + TABLE_PAD_PX + row * TABLE_CELL_H_PX + TABLE_INNER_H_PX / 2.0
    pose = (block.tracker_poses or {}).get(grid_tracker_id(table.id, row, col))
    rot = pose.rotation_deg if pose is not None else 0.0
    if pose is not None:
        cx, cy = pose.x, pose.y
    from app.its_orient import axis_unit

    half = TABLE_INNER_H_PX / 2.0
    dx, dy = axis_unit(rot, y_up=False)
    return (cx - dx * half, cy - dy * half), (cx + dx * half, cy + dy * half)


def asset_anchor(item: ItsPlacedItem, block: Optional[ItsPvBlock] = None) -> tuple[float, float]:
    if block is not None and has_geo(block) and item.kind != "table":
        return geo_asset_anchor(item)
    if item.kind == "its":
        return item.x + 44, item.y + 26
    if item.kind == "sectioning_box":
        return item.x + 32, item.y + 20
    if item.kind == "string_box":
        return item.x + 28, item.y + 18
    return item.x + 24, item.y + 18


def manhattan_m(dx_px: float, dy_px: float, sx: float, sy: float) -> float:
    return abs(dx_px) * sx + abs(dy_px) * sy


def combiner_for_string(block: ItsPvBlock, string_id: str) -> Optional[ItsPlacedItem]:
    parent_of = parent_of_map(block)
    box_ids = {item.id: item for item in items_of(block, "string_box")}
    cursor = parent_of.get(string_id)
    seen: set[str] = set()
    while cursor and cursor not in seen:
        seen.add(cursor)
        if cursor in box_ids:
            return box_ids[cursor]
        cursor = parent_of.get(cursor)
    # If CB level is skipped, use immediate parent item as the "box" for start-point.
    parent = parent_of.get(string_id)
    if parent:
        return next((item for item in block.items if item.id == parent), None)
    return None


def recompute_string_starts(block: ItsPvBlock) -> ItsPvBlock:
    """String start = tracker/table module end closest to the connected combiner (or parent).

    Cable length is Manhattan (axis-aligned) in metres using tracker table_width_m ×
    table_length_m mapped onto the 12×22 px cell (width E-W, length N-S).
    """
    specs = _spec_map(block)
    next_strings: list[ItsString] = []
    for string in block.strings:
        left, right = tracker_ends_for_string(block, string)
        box = combiner_for_string(block, string.id)
        table = next((item for item in items_of(block, "table") if item.id == string.table_id), None)
        tracker = None
        if table and table.spec_id:
            tracker = specs.get(table.spec_id)
        if tracker is None:
            tracker = first_spec(block, "tracker")
        sx, sy = table_scale_m_per_px(tracker, block)
        if box is None:
            next_strings.append(
                string.model_copy(
                    update={"start_x": left[0], "start_y": left[1], "cable_length_m": None, "cable_length_euclid_m": None}
                )
            )
            continue
        ax, ay = asset_anchor(box, block)
        d_left = manhattan_m(left[0] - ax, left[1] - ay, sx, sy)
        d_right = manhattan_m(right[0] - ax, right[1] - ay, sx, sy)
        if d_right < d_left:
            start = right
            length = d_right
        else:
            start = left
            length = d_left
        euclid = math.hypot((start[0] - ax) * sx, (start[1] - ay) * sy)
        next_strings.append(
            string.model_copy(
                update={
                    "start_x": start[0],
                    "start_y": start[1],
                    "cable_length_m": round(length, 3),
                    "cable_length_euclid_m": round(euclid, 3),
                }
            )
        )
    return block.model_copy(update={"strings": next_strings})


def remaining_capacity(
    block: ItsPvBlock,
    parent: ItsPlacedItem,
    extra_inputs: int,
    extra_current: float,
    tentative_children: dict[str, list[str]],
) -> bool:
    cap_in, cap_i = capacity_of(block, parent)
    used_inputs = len(tentative_children.get(parent.id, []))
    used_current = 0.0
    for child_id in tentative_children.get(parent.id, []):
        if any(s.id == child_id for s in block.strings):
            used_current += string_current(block, child_id)
        else:
            used_current += subtree_current(block, child_id)
    if cap_in is not None and used_inputs + extra_inputs > cap_in:
        return False
    if cap_i is not None and used_current + extra_current > cap_i + 1e-6:
        return False
    return True


def _item_xy(block: ItsPvBlock, asset_id: str) -> tuple[float, float]:
    for string in block.strings:
        if string.id == asset_id:
            left, _right = tracker_ends_for_string(block, string)
            if string.start_x is not None and string.start_y is not None:
                return string.start_x, string.start_y
            return left
    for item in block.items:
        if item.id == asset_id:
            return asset_anchor(item, block)
    return 0.0, 0.0


def auto_assign_nearest(
    block: ItsPvBlock, level_id: Optional[str] = None
) -> tuple[ItsPvBlock, dict[str, list[str]]]:
    """Greedy nearest parent with remaining input and current capacity.

    level_id None or 'all' walks every child→parent hop from the bottom.
    Unassigned children are listed per parent level id.
    """
    working = prepare_block(block)
    stack = connection_levels(working)
    hops: list[tuple[ItsElectricalLevel, ItsElectricalLevel]] = []
    for index, level in enumerate(stack[:-1]):
        parent_level = stack[index + 1]
        if level_id in (None, "", "all") or level.id == level_id:
            hops.append((level, parent_level))

    parent_of = dict(parent_of_map(working))
    unassigned: dict[str, list[str]] = {}

    for child_level, parent_level in hops:
        children = list(instances_for_level(working, child_level))
        parents = [p for p in instances_for_level(working, parent_level) if isinstance(p, ItsPlacedItem)]
        child_ids = {c.id for c in children}
        parent_ids = {p.id for p in parents}
        for cid in child_ids:
            current = parent_of.get(cid)
            if current in parent_ids:
                parent_of.pop(cid, None)
        working = set_parent_of(working, parent_of)

        tentative: dict[str, list[str]] = defaultdict(list)
        leftover: list[str] = []
        if is_string_level(child_level):
            from app.its_trackers import list_trackers, manhattan_to_cb, sweep_order

            trackers = sweep_order(list_trackers(working))
            for unit in trackers:
                extra_current = unit.current
                extra_inputs = unit.inputs
                ranked = sorted(
                    parents,
                    key=lambda parent: (
                        manhattan_to_cb(unit, parent, working),
                        parent.name,
                        parent.id,
                    ),
                )
                placed = False
                for parent in ranked:
                    if remaining_capacity(working, parent, extra_inputs, extra_current, tentative):
                        for sid in unit.string_ids:
                            tentative[parent.id].append(sid)
                            parent_of[sid] = parent.id
                        placed = True
                        break
                if not placed:
                    leftover.extend(unit.string_ids)
        else:
            for child in children:
                cx, cy = _item_xy(working, child.id)
                extra_current = subtree_current(working, child.id)
                ranked = sorted(
                    parents,
                    key=lambda parent: (
                        (cx - asset_anchor(parent, working)[0]) ** 2 + (cy - asset_anchor(parent, working)[1]) ** 2,
                        parent.name,
                        parent.id,
                    ),
                )
                placed = False
                for parent in ranked:
                    if remaining_capacity(working, parent, 1, extra_current, tentative):
                        tentative[parent.id].append(child.id)
                        parent_of[child.id] = parent.id
                        placed = True
                        break
                if not placed:
                    leftover.append(child.id)
        working = set_parent_of(working, parent_of)
        if leftover:
            unassigned[parent_level.id] = leftover

    return working, unassigned


def apply_capacity_patches(block: ItsPvBlock, patches: Iterable[ItsCapacityPatch]) -> ItsPvBlock:
    by_id = {patch.id: patch for patch in patches}
    items = []
    for item in block.items:
        patch = by_id.get(item.id)
        if not patch:
            items.append(item)
            continue
        updates = {}
        if patch.max_inputs is not None:
            updates["max_inputs"] = patch.max_inputs
        if patch.max_current_a is not None:
            updates["max_current_a"] = patch.max_current_a
        items.append(item.model_copy(update=updates) if updates else item)
    return block.model_copy(update={"items": items})


def apply_connection_table(
    block: ItsPvBlock,
    parent_of: dict[str, str],
    mode: str = "replace",
    capacities: Optional[list[ItsCapacityPatch]] = None,
) -> ItsPvBlock:
    working = prepare_block(block)
    if mode == "merge":
        merged = dict(parent_of_map(working))
        merged.update(parent_of)
        next_map = merged
    else:
        next_map = dict(parent_of)
    if capacities:
        working = apply_capacity_patches(working, capacities)
    return set_parent_of(working, next_map)


def default_catalog() -> list[ItsAssetSpec]:
    return [
        ItsAssetSpec(
            id="its-mod-580",
            name="580 W bifacial module",
            kind="module",
            manufacturer="Generic",
            model="G-580-BIF",
            pmp_w=580,
            voc_v=51.5,
            isc_a=14.2,
            vmp_v=43.2,
            imp_a=13.43,
            length_mm=2278,
            width_mm=1134,
            bifacial=True,
        ),
        ItsAssetSpec(
            id="its-str-28",
            name="String · 28 modules",
            kind="string",
            modules_in_series=28,
            polarity_notes="+ / − homopolar; keep polarity consistent at the string box.",
            module_spec_id="its-mod-580",
        ),
        ItsAssetSpec(
            id="its-trk-1p-56",
            name="1P tracker · 56 modules",
            kind="tracker",
            manufacturer="Generic",
            model="T-1P-56",
            modules_per_tracker=56,
            strings_per_tracker=2,
            table_length_m=64,
            table_width_m=2.4,
        ),
        ItsAssetSpec(
            id="its-sb-16",
            name="Combiner box 16-in",
            kind="string_box",
            manufacturer="Generic",
            model="CB-16",
            inputs=16,
            fuse_rating_a=16,
            outgoing_cable="DC L1 240 mm² Al",
            max_current_a=400,
            max_voltage_v=1500,
        ),
        ItsAssetSpec(
            id="its-sec-8",
            name="Sectioning box 8-in",
            kind="sectioning_box",
            manufacturer="Generic",
            model="SB-8",
            inputs=8,
            fuse_rating_a=250,
            outgoing_cable="DC L1 400 mm² Al",
            max_current_a=2500,
            max_voltage_v=1500,
        ),
        ItsAssetSpec(
            id="its-skid-2x3125",
            name="ITS 2 × 3.125 MW",
            kind="its",
            manufacturer="Generic",
            model="ITS-6.3",
            inverter_count=2,
            inverter_rating_kw=3125,
            transformer_mva=6.3,
            transformer_mv_kv=33,
            auxiliaries="LV aux board, HVAC, fire detection, SCADA I/O",
        ),
    ]


def default_block(name: str = "PV block 1", notes: str = "") -> ItsPvBlock:
    catalog = default_catalog()
    tables = [
        ItsPlacedItem(
            id="tbl-a",
            name="Table field A",
            kind="table",
            spec_id="its-trk-1p-56",
            x=48,
            y=48,
            rows=4,
            tables_per_row=8,
        ),
        ItsPlacedItem(
            id="tbl-b",
            name="Table field B",
            kind="table",
            spec_id="its-trk-1p-56",
            x=48,
            y=220,
            rows=4,
            tables_per_row=8,
        ),
    ]
    boxes = [
        ItsPlacedItem(
            id="sb-1",
            name="CB-01",
            kind="string_box",
            spec_id="its-sb-16",
            x=420,
            y=56,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-2",
            name="CB-02",
            kind="string_box",
            spec_id="its-sb-16",
            x=420,
            y=120,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-3",
            name="CB-03",
            kind="string_box",
            spec_id="its-sb-16",
            x=420,
            y=184,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-4",
            name="CB-04",
            kind="string_box",
            spec_id="its-sb-16",
            x=420,
            y=248,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-5",
            name="CB-05",
            kind="string_box",
            spec_id="its-sb-16",
            x=510,
            y=56,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-6",
            name="CB-06",
            kind="string_box",
            spec_id="its-sb-16",
            x=510,
            y=120,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-7",
            name="CB-07",
            kind="string_box",
            spec_id="its-sb-16",
            x=510,
            y=184,
            level_id="lvl-cb",
        ),
        ItsPlacedItem(
            id="sb-8",
            name="CB-08",
            kind="string_box",
            spec_id="its-sb-16",
            x=510,
            y=248,
            level_id="lvl-cb",
        ),
    ]
    sectioning = [
        ItsPlacedItem(
            id="sec-1",
            name="SB-01",
            kind="sectioning_box",
            spec_id="its-sec-8",
            x=580,
            y=80,
            level_id="lvl-sb",
        ),
        ItsPlacedItem(
            id="sec-2",
            name="SB-02",
            kind="sectioning_box",
            spec_id="its-sec-8",
            x=580,
            y=180,
            level_id="lvl-sb",
        ),
    ]
    skid = ItsPlacedItem(
        id="its-1",
        name="ITS-01",
        kind="its",
        spec_id="its-skid-2x3125",
        x=680,
        y=140,
        level_id="lvl-skid",
    )
    electrical = default_electrical_levels(include_sb=True, sb_count=2)
    for level in electrical:
        if level.key == LEVEL_KEY_CB:
            level.count = 8
        elif level.key == LEVEL_KEY_SB:
            level.count = 2
        elif level.key == LEVEL_KEY_SKID:
            level.count = 1
    hierarchy = ItsHierarchy(
        modules_per_string=28,
        strings_per_table=2,
        table_count=64,
        string_box_count=8,
        sectioning_box_count=2,
        its_count=1,
        auto_assign=True,
        levels=default_levels(),
        electrical_levels=electrical,
    )
    block = ItsPvBlock(
        id="its-block-1",
        name=name,
        notes=notes or "One PV block: strings → combiner boxes → sectioning boxes → ITS.",
        catalog=catalog,
        items=[*tables, *boxes, *sectioning, skid],
        hierarchy=hierarchy,
        view=LayoutView(),
        rotation_north_cw=True,
    )
    block = sync_strings_from_tables(block)
    return round_robin_assign(block)


def empty_block(block_id: str, name: str, notes: str = "") -> ItsPvBlock:
    return ItsPvBlock(
        id=block_id,
        name=name,
        notes=notes,
        catalog=default_catalog(),
        hierarchy=ItsHierarchy(electrical_levels=default_electrical_levels(include_sb=True, sb_count=0)),
        rotation_north_cw=True,
    )


def default_its_design() -> ItsDesign:
    return ItsDesign(blocks=[default_block()])


def find_block(design: ItsDesign, block_id: str) -> Optional[ItsPvBlock]:
    return next((block for block in design.blocks if block.id == block_id), None)


def replace_block(design: ItsDesign, block: ItsPvBlock) -> ItsDesign:
    blocks = [block if existing.id == block.id else existing for existing in design.blocks]
    if not any(existing.id == block.id for existing in design.blocks):
        blocks.append(block)
    return ItsDesign(blocks=blocks)
