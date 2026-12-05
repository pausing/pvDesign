"""Plant asset inventory: list, patch, Excel export/import (trackers, CB, SB, ITS)."""

from __future__ import annotations

import io
import math
from datetime import datetime, timezone
from typing import Any, Iterable, Optional
from uuid import uuid4

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from app.geo import geo_bbox, has_geo
from app.its_design import (
    TABLE_INNER_H_PX,
    TABLE_INNER_W_PX,
    capacity_of,
    children_of,
    first_spec,
    items_of,
    parent_of_map,
    prepare_block,
    set_parent_of,
    subtree_current,
    sync_strings_from_tables,
    table_scale_m_per_px,
    validate_block,
)
from app.its_trackers import list_trackers
from app.models import (
    GeoTracker,
    ItsPlacedItem,
    ItsPvBlock,
    PlantCrs,
    Project,
    TrackerPose,
)

ASSET_TYPES = ("tracker", "string_box", "sectioning_box", "its")
ASSETS_SHEET = "Assets"
INFO_SHEET = "Info"
LISTS_SHEET = "Lists"
ACCENT_FILL = PatternFill("solid", fgColor="3DCC8C")
HEADER_FONT = Font(name="IBM Plex Sans", bold=True, color="0C0E12")
BODY_FONT = Font(name="IBM Plex Sans")
BBOX_PAD_FRAC = 0.2
BBOX_PAD_MIN_M = 100.0
COORD_EPS = 1e-4

HEADERS = [
    "ID",
    "Type",
    "Name",
    "PV block",
    "PV block ID",
    "X",
    "Y",
    "Rotation deg",
    "Length m",
    "Width m",
    "Strings",
    "Tracker type",
    "Parent ID",
    "Parent name",
    "Max inputs",
    "Max current A",
    "Spec ID",
]


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def default_coord_space(project: Project) -> str:
    if project.crs and project.crs.epsg:
        return "crs"
    return "local"


def scale_for_block(block: ItsPvBlock) -> tuple[float, float]:
    if has_geo(block):
        return 1.0, 1.0
    tracker = first_spec(block, "tracker")
    return table_scale_m_per_px(tracker, block)


def canvas_to_local(x: float, y: float, sx: float, sy: float) -> tuple[float, float]:
    return x * sx, y * sy


def local_to_canvas(x_m: float, y_m: float, sx: float, sy: float) -> tuple[float, float]:
    return x_m / (sx or 1.0), y_m / (sy or 1.0)


def local_to_crs(x: float, y: float, crs: Optional[PlantCrs]) -> tuple[float, float]:
    if crs is None:
        return x, y
    return crs.origin_x + x, crs.origin_y + y


def crs_to_local(x: float, y: float, crs: Optional[PlantCrs]) -> tuple[float, float]:
    if crs is None:
        return x, y
    return x - crs.origin_x, y - crs.origin_y


def _export_xy(local_x: float, local_y: float, space: str, crs: Optional[PlantCrs]) -> tuple[float, float]:
    if space == "crs":
        return local_to_crs(local_x, local_y, crs)
    return local_x, local_y


def _import_xy(x: float, y: float, space: str, crs: Optional[PlantCrs]) -> tuple[float, float]:
    if space == "crs":
        return crs_to_local(x, y, crs)
    return x, y


def _round(value: Optional[float], digits: int = 6) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), digits)


def _parent_of_asset(block: ItsPvBlock, asset_id: str, string_ids: Iterable[str] = ()) -> Optional[str]:
    parent_of = parent_of_map(block)
    if asset_id in parent_of:
        return parent_of[asset_id]
    parents = {parent_of.get(sid) for sid in string_ids if parent_of.get(sid)}
    if len(parents) == 1:
        return next(iter(parents))
    return None


def _name_of(block: ItsPvBlock, asset_id: Optional[str]) -> Optional[str]:
    if not asset_id:
        return None
    for item in block.items:
        if item.id == asset_id:
            return item.name
    for geo in block.geo_trackers or []:
        if geo.id == asset_id:
            return geo.type or geo.id
    return asset_id


def list_block_assets(block: ItsPvBlock, *, project: Project) -> list[dict[str, Any]]:
    block = prepare_block(block)
    sx, sy = scale_for_block(block)
    rows: list[dict[str, Any]] = []
    by_id = {item.id: item for item in block.items}

    for unit in list_trackers(block):
        cx = (unit.x0 + unit.x1) / 2.0
        cy = (unit.y0 + unit.y1) / 2.0
        local_x, local_y = canvas_to_local(cx, cy, sx, sy)
        length_m = width_m = None
        tracker_type = ""
        if unit.geo:
            geo = next((t for t in block.geo_trackers if t.id == unit.id), None)
            if geo:
                length_m = geo.length_m
                width_m = geo.width_m
                tracker_type = geo.type
                local_x, local_y = geo.x, geo.y
        else:
            spec = first_spec(block, "tracker")
            length_m = spec.table_length_m if spec and spec.table_length_m else 64.0
            width_m = spec.table_width_m if spec and spec.table_width_m else 2.4
            pose = (block.tracker_poses or {}).get(unit.id)
            if pose and pose.name:
                unit = unit  # name applied in list_trackers
        parent_id = _parent_of_asset(block, unit.id, unit.string_ids)
        east, north = local_to_crs(local_x, local_y, project.crs)
        rows.append(
            {
                "id": unit.id,
                "type": "tracker",
                "name": unit.name,
                "pv_block": block.name,
                "pv_block_id": block.id,
                "x_local": _round(local_x),
                "y_local": _round(local_y),
                "x_crs": _round(east),
                "y_crs": _round(north),
                "rotation_deg": _round(unit.rotation_deg, 4),
                "length_m": _round(length_m, 4),
                "width_m": _round(width_m, 4),
                "strings": len(unit.string_ids),
                "tracker_type": tracker_type,
                "parent_id": parent_id,
                "parent_name": _name_of(block, parent_id),
                "max_inputs": None,
                "max_current_a": None,
                "spec_id": None,
                "field_id": unit.field_id,
            }
        )

    for kind in ("string_box", "sectioning_box", "its"):
        for item in items_of(block, kind):
            if has_geo(block):
                local_x, local_y = item.x, item.y
            else:
                local_x, local_y = canvas_to_local(item.x, item.y, sx, sy)
            east, north = local_to_crs(local_x, local_y, project.crs)
            parent_id = _parent_of_asset(block, item.id)
            spec = next((s for s in block.catalog if s.id == item.spec_id), None)
            rows.append(
                {
                    "id": item.id,
                    "type": kind,
                    "name": item.name,
                    "pv_block": block.name,
                    "pv_block_id": block.id,
                    "x_local": _round(local_x),
                    "y_local": _round(local_y),
                    "x_crs": _round(east),
                    "y_crs": _round(north),
                    "rotation_deg": _round(item.rotation_deg, 4),
                    "length_m": None,
                    "width_m": None,
                    "strings": None,
                    "tracker_type": "",
                    "parent_id": parent_id,
                    "parent_name": _name_of(block, parent_id),
                    "max_inputs": item.max_inputs if item.max_inputs is not None else (spec.inputs if spec else None),
                    "max_current_a": item.max_current_a if item.max_current_a is not None else (spec.max_current_a if spec else None),
                    "spec_id": item.spec_id,
                    "field_id": None,
                }
            )

    _ = by_id
    order = {t: i for i, t in enumerate(ASSET_TYPES)}
    rows.sort(key=lambda r: (order.get(r["type"], 9), r["pv_block"], r["name"] or "", r["id"]))
    return rows


def list_project_assets(project: Project, *, block_id: Optional[str] = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for block in project.its_design.blocks:
        if block_id and block.id != block_id:
            continue
        rows.extend(list_block_assets(block, project=project))
    return rows


def plant_bbox_local(project: Project) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for row in list_project_assets(project):
        if row["x_local"] is not None:
            xs.append(row["x_local"])
            ys.append(row["y_local"])
    for block in project.its_design.blocks:
        if has_geo(block):
            minx, miny, maxx, maxy = geo_bbox(block)
            xs.extend([minx, maxx])
            ys.extend([miny, maxy])
    if not xs:
        return 0.0, 0.0, 100.0, 100.0
    return min(xs), min(ys), max(xs), max(ys)


def _outside_bbox(x: float, y: float, bbox: tuple[float, float, float, float]) -> bool:
    minx, miny, maxx, maxy = bbox
    span = max(maxx - minx, maxy - miny, 1.0)
    pad = max(BBOX_PAD_MIN_M, span * BBOX_PAD_FRAC)
    return x < minx - pad or x > maxx + pad or y < miny - pad or y > maxy + pad


def _find_block(project: Project, block_id: Optional[str]) -> Optional[ItsPvBlock]:
    if block_id:
        return next((b for b in project.its_design.blocks if b.id == block_id), None)
    return project.its_design.blocks[0] if project.its_design.blocks else None


def _find_asset_block(project: Project, asset_id: str) -> Optional[ItsPvBlock]:
    for block in project.its_design.blocks:
        if any(t.id == asset_id for t in list_trackers(block)):
            return block
        if any(item.id == asset_id for item in block.items):
            return block
        if any(g.id == asset_id for g in block.geo_trackers or []):
            return block
    return None


def _replace_block(project: Project, block: ItsPvBlock) -> None:
    project.its_design.blocks = [block if b.id == block.id else b for b in project.its_design.blocks]


def _set_parent(block: ItsPvBlock, child_ids: list[str], parent_id: Optional[str]) -> ItsPvBlock:
    parent_of = dict(parent_of_map(block))
    for cid in child_ids:
        if parent_id:
            parent_of[cid] = parent_id
        else:
            parent_of.pop(cid, None)
    return set_parent_of(block, parent_of)


def _tracker_string_ids(block: ItsPvBlock, tracker_id: str) -> list[str]:
    unit = next((t for t in list_trackers(block) if t.id == tracker_id), None)
    if unit:
        return list(unit.string_ids)
    return [s.id for s in block.strings if s.table_id == tracker_id]


def _known_parent_ids(block: ItsPvBlock) -> set[str]:
    return {item.id for item in block.items if item.kind in ("string_box", "sectioning_box", "its", "node")}


def apply_asset_patch(
    project: Project,
    asset_id: str,
    patch: dict[str, Any],
    *,
    coord_space: str = "local",
) -> Project:
    block = _find_asset_block(project, asset_id)
    if block is None:
        raise KeyError(f"Unknown asset {asset_id}")
    space = coord_space if coord_space in ("local", "crs") else "local"
    crs = project.crs
    sx, sy = scale_for_block(block)
    working = block

    unit = next((t for t in list_trackers(working) if t.id == asset_id), None)
    item = next((i for i in working.items if i.id == asset_id), None)
    geo = next((g for g in working.geo_trackers or [] if g.id == asset_id), None)

    def current_local() -> tuple[float, float]:
        if geo is not None:
            return geo.x, geo.y
        if unit is not None:
            cx = (unit.x0 + unit.x1) / 2.0
            cy = (unit.y0 + unit.y1) / 2.0
            return canvas_to_local(cx, cy, sx, sy)
        if item is not None:
            if has_geo(working):
                return item.x, item.y
            return canvas_to_local(item.x, item.y, sx, sy)
        return 0.0, 0.0

    def xy_from_patch() -> Optional[tuple[float, float]]:
        if "x" not in patch and "y" not in patch:
            return None
        cur_x, cur_y = current_local()
        ex, ey = _export_xy(cur_x, cur_y, space, crs)
        x = float(patch["x"]) if patch.get("x") is not None else ex
        y = float(patch["y"]) if patch.get("y") is not None else ey
        return _import_xy(x, y, space, crs)

    local_xy = xy_from_patch()

    if geo is not None:
        updates: dict[str, Any] = {}
        if patch.get("name") is not None:
            updates["type"] = patch["name"]
        if patch.get("tracker_type") is not None:
            updates["type"] = patch["tracker_type"]
        if local_xy:
            updates["x"], updates["y"] = local_xy
        if patch.get("rotation_deg") is not None:
            updates["rotation_deg"] = float(patch["rotation_deg"])
        if patch.get("length_m") is not None:
            updates["length_m"] = float(patch["length_m"])
        if patch.get("width_m") is not None:
            updates["width_m"] = float(patch["width_m"])
        if patch.get("strings") is not None:
            updates["strings"] = max(1, int(patch["strings"]))
        geos = [g.model_copy(update=updates) if g.id == asset_id else g for g in working.geo_trackers]
        working = working.model_copy(update={"geo_trackers": geos})
        if patch.get("strings") is not None:
            working = sync_strings_from_tables(working)
    elif unit is not None:
        poses = dict(working.tracker_poses or {})
        cur = poses.get(asset_id)
        cx = (unit.x0 + unit.x1) / 2.0
        cy = (unit.y0 + unit.y1) / 2.0
        rot = float(patch["rotation_deg"]) if patch.get("rotation_deg") is not None else (cur.rotation_deg if cur else unit.rotation_deg)
        name = patch.get("name") if patch.get("name") is not None else (cur.name if cur else None)
        moved = False
        if local_xy:
            ncx, ncy = local_to_canvas(local_xy[0], local_xy[1], sx, sy)
            if abs(ncx - cx) > COORD_EPS or abs(ncy - cy) > COORD_EPS:
                cx, cy = ncx, ncy
                moved = True
        renamed = bool(name and name != unit.name)
        rotated = abs(rot - unit.rotation_deg) > COORD_EPS
        if moved or renamed or rotated or cur is not None:
            poses[asset_id] = TrackerPose(x=cx, y=cy, rotation_deg=rot, name=name)
            working = working.model_copy(update={"tracker_poses": poses})
        if patch.get("length_m") is not None or patch.get("width_m") is not None or patch.get("strings") is not None:
            spec = first_spec(working, "tracker")
            if spec:
                su: dict[str, Any] = {}
                if patch.get("length_m") is not None:
                    su["table_length_m"] = float(patch["length_m"])
                if patch.get("width_m") is not None:
                    su["table_width_m"] = float(patch["width_m"])
                if patch.get("strings") is not None:
                    su["strings_per_tracker"] = max(1, int(patch["strings"]))
                working = working.model_copy(
                    update={"catalog": [s.model_copy(update=su) if s.id == spec.id else s for s in working.catalog]}
                )
                if "strings_per_tracker" in su:
                    working = sync_strings_from_tables(working)
        if patch.get("tracker_type"):
            poses[asset_id] = poses[asset_id].model_copy(update={"name": patch["tracker_type"]})
            working = working.model_copy(update={"tracker_poses": poses})
    elif item is not None:
        iu: dict[str, Any] = {}
        if patch.get("name") is not None:
            iu["name"] = patch["name"]
        if local_xy:
            if has_geo(working):
                iu["x"], iu["y"] = local_xy
            else:
                iu["x"], iu["y"] = local_to_canvas(local_xy[0], local_xy[1], sx, sy)
        if patch.get("rotation_deg") is not None:
            iu["rotation_deg"] = float(patch["rotation_deg"])
        if patch.get("max_inputs") is not None:
            iu["max_inputs"] = int(patch["max_inputs"]) if patch["max_inputs"] != "" else None
        if patch.get("max_current_a") is not None:
            iu["max_current_a"] = float(patch["max_current_a"]) if patch["max_current_a"] != "" else None
        working = working.model_copy(
            update={"items": [i.model_copy(update=iu) if i.id == asset_id else i for i in working.items]}
        )

    if patch.get("clear_parent"):
        kids = _tracker_string_ids(working, asset_id) if (geo or unit) else [asset_id]
        working = _set_parent(working, kids, None)
    elif "parent_id" in patch:
        parent_id = patch.get("parent_id") or None
        kids = _tracker_string_ids(working, asset_id) if (geo is not None or unit is not None) else [asset_id]
        working = _set_parent(working, kids, parent_id)

    working = prepare_block(working)
    _replace_block(project, working)
    return project


def offset_assets(project: Project, ids: list[str], dx: float, dy: float, *, coord_space: str = "local") -> Project:
    if not ids:
        return project
    space = coord_space if coord_space in ("local", "crs") else "local"
    # CRS offsets on a projected plant equal local metre offsets.
    local_dx, local_dy = dx, dy
    if space == "crs":
        local_dx, local_dy = dx, dy
    for asset_id in ids:
        block = _find_asset_block(project, asset_id)
        if block is None:
            continue
        row = next((r for r in list_block_assets(block, project=project) if r["id"] == asset_id), None)
        if row is None:
            continue
        apply_asset_patch(
            project,
            asset_id,
            {"x": (row["x_local"] or 0) + local_dx, "y": (row["y_local"] or 0) + local_dy},
            coord_space="local",
        )
    return project


def _capacity_warnings(block: ItsPvBlock) -> list[str]:
    notes: list[str] = []
    prepared = prepare_block(block)
    for item in prepared.items:
        if item.kind not in ("string_box", "sectioning_box", "its", "node"):
            continue
        cap_in, cap_i = capacity_of(prepared, item)
        used = len(children_of(prepared, item.id))
        amps = subtree_current(prepared, item.id)
        if cap_in is not None and used > cap_in:
            notes.append(f"{item.name} overloaded: {used}/{cap_in} inputs")
        if cap_i is not None and amps > cap_i + 1e-6:
            notes.append(f"{item.name} overloaded: {amps:.1f}/{cap_i} A")
    return notes


def create_asset(project: Project, row: dict[str, Any], *, coord_space: str = "local") -> str:
    block = _find_block(project, row.get("pv_block_id")) or _find_block(project, None)
    if block is None:
        raise ValueError("Plant has no PV block to attach a new asset.")
    kind = row.get("type") or "string_box"
    if kind not in ASSET_TYPES:
        raise ValueError(f"Unknown type {kind}")
    asset_id = (row.get("id") or "").strip() or _new_id(kind[:3])
    space = coord_space
    crs = project.crs
    x_raw, y_raw = float(row.get("x") or 0), float(row.get("y") or 0)
    local_x, local_y = _import_xy(x_raw, y_raw, space, crs)
    sx, sy = scale_for_block(block)
    rot = float(row["rotation_deg"]) if row.get("rotation_deg") not in (None, "") else 0.0
    name = (row.get("name") or "").strip() or asset_id

    if kind == "tracker":
        if has_geo(block):
            tracker = GeoTracker(
                id=asset_id,
                type=row.get("tracker_type") or name,
                x=local_x,
                y=local_y,
                rotation_deg=rot,
                length_m=float(row["length_m"]) if row.get("length_m") not in (None, "") else 64.0,
                width_m=float(row["width_m"]) if row.get("width_m") not in (None, "") else 2.4,
                strings=max(1, int(row["strings"])) if row.get("strings") not in (None, "") else 2,
                pv_block_id=block.id,
            )
            working = block.model_copy(update={"geo_trackers": [*block.geo_trackers, tracker]})
            working = sync_strings_from_tables(working)
        else:
            spec = first_spec(block, "tracker")
            cx, cy = local_to_canvas(local_x, local_y, sx, sy)
            item = ItsPlacedItem(
                id=asset_id if ":" not in asset_id else _new_id("tbl"),
                name=name,
                kind="table",
                spec_id=spec.id if spec else None,
                x=cx,
                y=cy,
                rows=1,
                tables_per_row=1,
                rotation_deg=rot,
            )
            working = block.model_copy(update={"items": [*block.items, item]})
            working = sync_strings_from_tables(working)
            asset_id = item.id
    else:
        spec = first_spec(block, kind)
        if has_geo(block):
            ix, iy = local_x, local_y
        else:
            ix, iy = local_to_canvas(local_x, local_y, sx, sy)
        item = ItsPlacedItem(
            id=asset_id,
            name=name,
            kind=kind,  # type: ignore[arg-type]
            spec_id=spec.id if spec else None,
            x=ix,
            y=iy,
            rotation_deg=rot,
            max_inputs=int(row["max_inputs"]) if row.get("max_inputs") not in (None, "") else None,
            max_current_a=float(row["max_current_a"]) if row.get("max_current_a") not in (None, "") else None,
        )
        working = block.model_copy(update={"items": [*block.items, item]})

    parent_id = (row.get("parent_id") or "").strip() or None
    if parent_id:
        kids = _tracker_string_ids(working, asset_id) if kind == "tracker" else [asset_id]
        if not kids:
            kids = [asset_id]
        working = _set_parent(working, kids, parent_id)
    working = prepare_block(working)
    _replace_block(project, working)
    return asset_id


def delete_asset(project: Project, asset_id: str) -> None:
    block = _find_asset_block(project, asset_id)
    if block is None:
        return
    geos = [g for g in block.geo_trackers or [] if g.id != asset_id]
    items = [i for i in block.items if i.id != asset_id]
    poses = {k: v for k, v in (block.tracker_poses or {}).items() if k != asset_id}
    parent_of = {c: p for c, p in parent_of_map(block).items() if c != asset_id and p != asset_id}
    working = block.model_copy(update={"geo_trackers": geos, "items": items, "tracker_poses": poses})
    working = set_parent_of(working, parent_of)
    if has_geo(working) or items_of(working, "table"):
        working = sync_strings_from_tables(working)
    _replace_block(project, prepare_block(working))


def build_assets_workbook(project: Project, *, coord_space: Optional[str] = None) -> bytes:
    space = coord_space or default_coord_space(project)
    rows = list_project_assets(project)
    wb = Workbook()
    info = wb.active
    info.title = INFO_SHEET
    crs = project.crs
    meta = [
        ("Plant name", project.name),
        ("Plant ID", project.id),
        ("EPSG", crs.epsg if crs else ""),
        ("Origin X", crs.origin_x if crs else ""),
        ("Origin Y", crs.origin_y if crs else ""),
        ("Units", "m"),
        ("Coordinate space", space),
        ("Export date", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        (
            "Instructions",
            "Do not change the ID column for existing assets (used for matching). "
            "Type must be tracker, string_box, sectioning_box, or its. "
            "X/Y are easting/northing when Coordinate space is crs, else local metres from the plant origin. "
            "Leave ID blank to create a new asset on import. "
            "Assets missing from this file are kept unless you enable delete-missing on import. "
            "Parent ID must match a combiner, sectioning box, or ITS in the plant (or a new row in this file).",
        ),
    ]
    info["A1"] = "ITS Design — plant assets"
    info["A1"].font = Font(name="IBM Plex Sans", bold=True, size=14)
    for i, (key, value) in enumerate(meta, start=3):
        info.cell(i, 1, key).font = Font(name="IBM Plex Sans", bold=True)
        info.cell(i, 2, value).font = BODY_FONT
    info.column_dimensions["A"].width = 22
    info.column_dimensions["B"].width = 100

    lists = wb.create_sheet(LISTS_SHEET)
    lists["A1"] = "Type"
    for i, t in enumerate(ASSET_TYPES, start=2):
        lists.cell(i, 1, t)
    lists["B1"] = "Parent ID"
    parent_ids = sorted({r["id"] for r in rows if r["type"] != "tracker"})
    for i, pid in enumerate(parent_ids, start=2):
        lists.cell(i, 2, pid)

    ws = wb.create_sheet(ASSETS_SHEET, 1)
    for col, header in enumerate(HEADERS, start=1):
        cell = ws.cell(1, col, header)
        cell.fill = ACCENT_FILL
        cell.font = HEADER_FONT
    for r_i, row in enumerate(rows, start=2):
        x, y = _export_xy(row["x_local"] or 0, row["y_local"] or 0, space, crs)
        values = [
            row["id"],
            row["type"],
            row["name"],
            row["pv_block"],
            row["pv_block_id"],
            _round(x),
            _round(y),
            row["rotation_deg"],
            row["length_m"],
            row["width_m"],
            row["strings"],
            row["tracker_type"],
            row["parent_id"],
            row["parent_name"],
            row["max_inputs"],
            row["max_current_a"],
            row["spec_id"],
        ]
        for c_i, value in enumerate(values, start=1):
            cell = ws.cell(r_i, c_i, value)
            cell.font = BODY_FONT
    type_dv = DataValidation(type="list", formula1="Lists!$A$2:$A$5", allow_blank=False)
    ws.add_data_validation(type_dv)
    type_dv.add("B2:B5000")
    if parent_ids:
        last = len(parent_ids) + 1
        parent_dv = DataValidation(type="list", formula1=f"Lists!$B$2:$B${last}", allow_blank=True)
        ws.add_data_validation(parent_dv)
        parent_dv.add("M2:M5000")
    for col, width in enumerate([28, 16, 28, 18, 28, 14, 14, 12, 12, 12, 10, 16, 28, 22, 12, 14, 28], start=1):
        ws.column_dimensions[get_column_letter(col)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _parse_number(value: Any, field: str, row_num: int, errors: list[str]) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and math.isnan(value):
            errors.append(f"Row {row_num}: {field} is not numeric")
            return None
        return float(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        errors.append(f"Row {row_num}: {field} is not numeric ({value!r})")
        return None


def _read_info_space(wb) -> Optional[str]:
    if INFO_SHEET not in wb.sheetnames:
        return None
    ws = wb[INFO_SHEET]
    for row in ws.iter_rows(min_row=1, max_col=2, values_only=True):
        key = _cell_str(row[0]).lower() if row else ""
        if "coordinate space" in key or key == "coords" or key == "coordinate_space":
            val = _cell_str(row[1] if len(row) > 1 else "").lower()
            if val in ("crs", "local"):
                return val
            if "easting" in val or "crs" in val:
                return "crs"
            if "local" in val:
                return "local"
    return None


def _header_index(ws) -> dict[str, int]:
    mapping: dict[str, int] = {}
    aliases = {
        "id": ("id", "asset id", "asset_id"),
        "type": ("type", "kind"),
        "name": ("name",),
        "pv_block": ("pv block", "block", "pv_block"),
        "pv_block_id": ("pv block id", "block id", "pv_block_id"),
        "x": ("x", "x (m)", "x (m local)", "easting", "x (easting)", "x_local", "x_crs"),
        "y": ("y", "y (m)", "y (m local)", "northing", "y (northing)", "y_local", "y_crs"),
        "rotation_deg": ("rotation deg", "rotation", "rotation_deg"),
        "length_m": ("length m", "length", "length_m"),
        "width_m": ("width m", "width", "width_m"),
        "strings": ("strings",),
        "tracker_type": ("tracker type", "tracker_type", "type name"),
        "parent_id": ("parent id", "parent_id", "parent"),
        "parent_name": ("parent name", "parent_name"),
        "max_inputs": ("max inputs", "max_inputs", "inputs"),
        "max_current_a": ("max current a", "max_current_a", "max current"),
        "spec_id": ("spec id", "spec_id"),
        "coordinate_space": ("coordinate space", "coords", "coord_space"),
    }
    header_space: Optional[str] = None
    for cell in ws[1]:
        label = _cell_str(cell.value).lower()
        if not label:
            continue
        if "easting" in label:
            header_space = "crs"
        if "northing" in label:
            header_space = "crs"
        if "local" in label:
            header_space = header_space or "local"
        for key, names in aliases.items():
            if label in names or label.replace("_", " ") in names:
                mapping[key] = cell.column
    mapping["_header_space"] = header_space  # type: ignore[assignment]
    return mapping


def parse_assets_workbook(data: bytes, project: Project, *, coord_space: Optional[str] = None) -> dict[str, Any]:
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except InvalidFileException as exc:
        raise ValueError("Not a valid .xlsx workbook.") from exc
    if ASSETS_SHEET in wb.sheetnames:
        ws = wb[ASSETS_SHEET]
    else:
        ws = wb.worksheets[-1] if INFO_SHEET in wb.sheetnames and len(wb.worksheets) > 1 else wb.active
    headers = _header_index(ws)
    if "id" not in headers or "type" not in headers:
        raise ValueError("Assets sheet needs ID and Type columns.")
    space = coord_space or _read_info_space(wb) or headers.get("_header_space") or default_coord_space(project)
    if space not in ("crs", "local"):
        space = default_coord_space(project)

    existing = {row["id"]: row for row in list_project_assets(project)}
    bbox = plant_bbox_local(project)
    errors: list[str] = []
    warnings: list[str] = []
    file_rows: list[dict[str, Any]] = []
    seen_ids: dict[str, int] = {}

    for r in range(2, ws.max_row + 1):
        def col(key: str) -> Any:
            idx = headers.get(key)
            return ws.cell(r, idx).value if idx else None

        asset_id = _cell_str(col("id"))
        typ = _cell_str(col("type")).lower().replace(" ", "_")
        if typ in ("cb", "combiner", "combiner_box"):
            typ = "string_box"
        if typ in ("sb", "sectioning"):
            typ = "sectioning_box"
        if typ in ("skid", "its_skid"):
            typ = "its"
        if typ in ("table", "geo_tracker"):
            typ = "tracker"
        name = _cell_str(col("name"))
        if not asset_id and not typ and not name:
            continue
        if typ and typ not in ASSET_TYPES:
            errors.append(f"Row {r}: unknown Type {typ!r}")
        x = _parse_number(col("x"), "X", r, errors)
        y = _parse_number(col("y"), "Y", r, errors)
        rot = _parse_number(col("rotation_deg"), "Rotation", r, errors)
        length = _parse_number(col("length_m"), "Length", r, errors)
        width = _parse_number(col("width_m"), "Width", r, errors)
        strings = _parse_number(col("strings"), "Strings", r, errors)
        max_in = _parse_number(col("max_inputs"), "Max inputs", r, errors)
        max_i = _parse_number(col("max_current_a"), "Max current", r, errors)
        if asset_id:
            if asset_id in seen_ids:
                errors.append(f"Row {r}: duplicate ID {asset_id} (also row {seen_ids[asset_id]})")
            else:
                seen_ids[asset_id] = r
        local_x = local_y = None
        if x is not None and y is not None:
            local_x, local_y = _import_xy(x, y, space, project.crs)
            if _outside_bbox(local_x, local_y, bbox):
                warnings.append(f"Row {r}: {asset_id or name or typ} is far outside the plant bounding box")
        file_rows.append(
            {
                "row": r,
                "id": asset_id,
                "type": typ,
                "name": name,
                "pv_block": _cell_str(col("pv_block")),
                "pv_block_id": _cell_str(col("pv_block_id")),
                "x": x,
                "y": y,
                "x_local": local_x,
                "y_local": local_y,
                "rotation_deg": rot,
                "length_m": length,
                "width_m": width,
                "strings": int(strings) if strings is not None else None,
                "tracker_type": _cell_str(col("tracker_type")),
                "parent_id": _cell_str(col("parent_id")),
                "parent_name": _cell_str(col("parent_name")),
                "max_inputs": int(max_in) if max_in is not None else None,
                "max_current_a": max_i,
                "spec_id": _cell_str(col("spec_id")),
            }
        )

    known_parents = set()
    for block in project.its_design.blocks:
        known_parents |= _known_parent_ids(block)
    new_ids = {row["id"] for row in file_rows if row["id"] and row["id"] not in existing}
    known_parents |= {row["id"] for row in file_rows if row["type"] in ("string_box", "sectioning_box", "its") and row["id"]}

    moved: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    new_rows: list[dict[str, Any]] = []
    for row in file_rows:
        if row["parent_id"] and row["parent_id"] not in known_parents and row["parent_id"] not in new_ids:
            errors.append(f"Row {row['row']}: unknown parent ID {row['parent_id']}")
        rid = row["id"]
        if not rid or rid not in existing:
            new_rows.append({"id": rid or f"(new row {row['row']})", "type": row["type"], "name": row["name"]})
            continue
        cur = existing[rid]
        fields: list[str] = []
        if row["x_local"] is not None and abs((cur["x_local"] or 0) - row["x_local"]) > COORD_EPS:
            fields.append("x")
        if row["y_local"] is not None and abs((cur["y_local"] or 0) - row["y_local"]) > COORD_EPS:
            fields.append("y")
        if fields:
            moved.append(
                {
                    "id": rid,
                    "from": [cur["x_local"], cur["y_local"]],
                    "to": [row["x_local"], row["y_local"]],
                }
            )
        attr_fields = []
        if row["name"] and row["name"] != (cur["name"] or ""):
            attr_fields.append("name")
        if row["rotation_deg"] is not None and abs((cur["rotation_deg"] or 0) - row["rotation_deg"]) > COORD_EPS:
            attr_fields.append("rotation_deg")
        if row["parent_id"] != (cur["parent_id"] or "") and not (not row["parent_id"] and not cur["parent_id"]):
            attr_fields.append("parent_id")
        if row["type"] and row["type"] != cur["type"]:
            attr_fields.append("type")
        if row["strings"] is not None and row["strings"] != cur["strings"]:
            attr_fields.append("strings")
        if row["length_m"] is not None and cur["length_m"] is not None and abs(cur["length_m"] - row["length_m"]) > COORD_EPS:
            attr_fields.append("length_m")
        if row["width_m"] is not None and cur["width_m"] is not None and abs(cur["width_m"] - row["width_m"]) > COORD_EPS:
            attr_fields.append("width_m")
        if row["max_inputs"] is not None and row["max_inputs"] != cur["max_inputs"]:
            attr_fields.append("max_inputs")
        if row["max_current_a"] is not None and cur["max_current_a"] is not None and abs((cur["max_current_a"] or 0) - row["max_current_a"]) > COORD_EPS:
            attr_fields.append("max_current_a")
        if row["tracker_type"] and row["tracker_type"] != (cur["tracker_type"] or ""):
            attr_fields.append("tracker_type")
        if attr_fields:
            changed.append({"id": rid, "fields": attr_fields})

    missing = [{"id": aid, "type": existing[aid]["type"], "name": existing[aid]["name"]} for aid in existing if aid not in seen_ids]

    preview = {
        "coord_space": space,
        "rows": len(file_rows),
        "moved": moved,
        "changed": changed,
        "new": new_rows,
        "missing": missing,
        "errors": errors,
        "warnings": warnings,
    }
    return {"preview": preview, "rows": file_rows, "coord_space": space}


def apply_assets_workbook(
    project: Project,
    parsed: dict[str, Any],
    *,
    update_existing: bool = True,
    create_new: bool = True,
    delete_missing: bool = False,
) -> dict[str, Any]:
    preview = parsed["preview"]
    if preview["errors"]:
        return {"applied": False, "preview": preview, "project": project}
    space = parsed.get("coord_space") or preview.get("coord_space") or default_coord_space(project)
    created_ids: list[str] = []
    if create_new:
        pending = [
            row
            for row in parsed["rows"]
            if not (row["id"] and _find_asset_block(project, row["id"]))
        ]
        pending.sort(key=lambda r: 0 if r.get("type") in ("string_box", "sectioning_box", "its") else 1)
        for row in pending:
            created_ids.append(create_asset(project, row, coord_space=space))

    if update_existing:
        for row in parsed["rows"]:
            if not row["id"]:
                continue
            if _find_asset_block(project, row["id"]) is None:
                continue
            if row["id"] in created_ids:
                continue
            patch: dict[str, Any] = {}
            if row["name"]:
                patch["name"] = row["name"]
            if row["x"] is not None:
                patch["x"] = row["x"]
            if row["y"] is not None:
                patch["y"] = row["y"]
            if row["rotation_deg"] is not None:
                patch["rotation_deg"] = row["rotation_deg"]
            if row["length_m"] is not None:
                patch["length_m"] = row["length_m"]
            if row["width_m"] is not None:
                patch["width_m"] = row["width_m"]
            if row["strings"] is not None:
                patch["strings"] = row["strings"]
            if row["tracker_type"]:
                patch["tracker_type"] = row["tracker_type"]
            if row["max_inputs"] is not None:
                patch["max_inputs"] = row["max_inputs"]
            if row["max_current_a"] is not None:
                patch["max_current_a"] = row["max_current_a"]
            if row.get("parent_id") is not None:
                if row["parent_id"]:
                    patch["parent_id"] = row["parent_id"]
                else:
                    patch["clear_parent"] = True
            apply_asset_patch(project, row["id"], patch, coord_space=space)

    deleted_ids: list[str] = []
    if delete_missing:
        keep = {row["id"] for row in parsed["rows"] if row["id"]} | set(created_ids)
        for row in list_project_assets(project):
            if row["id"] not in keep:
                deleted_ids.append(row["id"])
        for aid in deleted_ids:
            delete_asset(project, aid)

    cap_warns: list[str] = []
    for block in project.its_design.blocks:
        cap_warns.extend(_capacity_warnings(block))
    if cap_warns:
        preview = {**preview, "warnings": [*preview["warnings"], *cap_warns]}

    return {
        "applied": True,
        "preview": preview,
        "project": project,
        "created_ids": created_ids,
        "deleted_ids": deleted_ids,
        "validation": [validate_block(b) for b in project.its_design.blocks],
    }
