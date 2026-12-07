"""Excel connection table: template, parse/preview, export.

One row per lowest-level (string) instance. Columns: String ID, String name,
then one column per higher electrical level (parent id or name), optional
capacity columns, cable length (Manhattan, metres), start X/Y (layout px).
"""

from __future__ import annotations

import io
from typing import Any, Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from app.its_design import (
    CABLE_METRIC,
    apply_connection_table,
    asset_anchor,
    capacity_of,
    connection_levels,
    instances_for_level,
    is_string_level,
    parent_of_map,
    prepare_block,
)
from app.models import ItsCapacityPatch, ItsPlacedItem, ItsPvBlock, ItsString

SHEET = "Connections"
README_SHEET = "README"
ACCENT_FILL = PatternFill("solid", fgColor="3DCC8C")
HEADER_FONT = Font(name="IBM Plex Sans", bold=True, color="0C0E12")
BODY_FONT = Font(name="IBM Plex Sans")


def _higher_levels(block: ItsPvBlock):
    stack = connection_levels(block)
    if not stack:
        return []
    if is_string_level(stack[0]):
        return stack[1:]
    return stack


def _name_index(block: ItsPvBlock) -> dict[str, ItsPlacedItem | ItsString]:
    index: dict[str, ItsPlacedItem | ItsString] = {}
    for item in block.items:
        index[item.id.lower()] = item
        index[item.name.strip().lower()] = item
    for string in block.strings:
        index[string.id.lower()] = string
        index[string.name.strip().lower()] = string
    return index


def _headers(block: ItsPvBlock) -> list[str]:
    higher = _higher_levels(block)
    headers = ["String ID", "String name"]
    for level in higher:
        headers.append(level.label)
    for level in higher:
        headers.append(f"{level.label} max inputs")
        headers.append(f"{level.label} max current (A)")
    headers.extend(["Cable length (m)", "Start X (px)", "Start Y (px)"])
    return headers


def connection_rows(block: ItsPvBlock) -> list[dict[str, Any]]:
    block = prepare_block(block)
    higher = _higher_levels(block)
    parent_of = parent_of_map(block)
    by_id = {item.id: item for item in block.items}
    rows: list[dict[str, Any]] = []
    for string in block.strings:
        parents: dict[str, Optional[str]] = {}
        parent_names: dict[str, Optional[str]] = {}
        cursor = parent_of.get(string.id)
        seen: set[str] = set()
        chain: list[str] = []
        while cursor and cursor not in seen:
            seen.add(cursor)
            chain.append(cursor)
            cursor = parent_of.get(cursor)
        for level in higher:
            inst_ids = {item.id for item in instances_for_level(block, level)}
            found = next((cid for cid in chain if cid in inst_ids), None)
            parents[level.id] = found
            if found and found in by_id:
                parent_names[level.id] = by_id[found].name
            else:
                parent_names[level.id] = found
        rows.append(
            {
                "string_id": string.id,
                "string_name": string.name,
                "parents": parents,
                "parent_names": parent_names,
                "cable_length_m": string.cable_length_m,
                "start_x": string.start_x,
                "start_y": string.start_y,
            }
        )
    return rows


def _write_readme(wb: Workbook, block: ItsPvBlock) -> None:
    ws = wb.create_sheet(README_SHEET, 0)
    lines = [
        "ITS Design — electrical connection table",
        "",
        "One row per string (lowest electrical level). Fill the parent columns with",
        "the id or name of the asset on that level (combiner box, sectioning box, skid, …).",
        "",
        f"Cable length is {CABLE_METRIC} (axis-aligned) in metres. Each tracker cell’s",
        "12×22 px inner rectangle maps to that tracker’s table_width_m (E-W) × table_length_m (N-S).",
        "Rotation 0 = tracker axis north-south; degrees clockwise from north.",
        "(defaults 64 m × 2.4 m). The string starts at the module end of its tracker",
        "closest to the connected combiner box; length is recomputed when parents change.",
        "",
        "Optional capacity columns (max inputs / max current) apply to the named parent",
        "on that row. Leave blank to keep the catalog rating.",
        "",
        "Enabled levels for this plant:",
    ]
    for level in connection_levels(block):
        lines.append(f"  • {level.label} ({level.key}, id={level.id})")
    for row, text in enumerate(lines, start=1):
        cell = ws.cell(row, 1, text)
        cell.font = Font(name="IBM Plex Sans", bold=(row == 1), size=14 if row == 1 else 11)
    ws.column_dimensions["A"].width = 92


def build_connection_workbook(block: ItsPvBlock, *, filled: bool) -> bytes:
    block = prepare_block(block)
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    headers = _headers(block)
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(1, col, header)
        cell.fill = ACCENT_FILL
        cell.font = HEADER_FONT
    higher = _higher_levels(block)
    rows = connection_rows(block) if filled else [{"string_id": s.id, "string_name": s.name, "parents": {}, "parent_names": {}, "cable_length_m": None, "start_x": None, "start_y": None} for s in block.strings]
    by_id = {item.id: item for item in block.items}
    for r_i, row in enumerate(rows, start=2):
        values: list[Any] = [row["string_id"], row["string_name"]]
        for level in higher:
            name = row.get("parent_names", {}).get(level.id)
            pid = row.get("parents", {}).get(level.id)
            values.append(name or pid or "")
        for level in higher:
            pid = row.get("parents", {}).get(level.id) if filled else None
            item = by_id.get(pid) if pid else None
            if item:
                cap_in, cap_i = capacity_of(block, item)
                values.append(cap_in)
                values.append(cap_i)
            else:
                values.append(None)
                values.append(None)
        values.extend([row.get("cable_length_m"), row.get("start_x"), row.get("start_y")])
        for col, value in enumerate(values, start=1):
            cell = ws.cell(r_i, col, value)
            cell.font = BODY_FONT
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 22
    _write_readme(wb, block)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _norm(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _col_map(headers: list[str], block: ItsPvBlock) -> dict[str, int]:
    lower = [h.strip().lower() for h in headers]
    mapping: dict[str, int] = {}
    aliases = {
        "string_id": ("string id", "string_id", "id"),
        "string_name": ("string name", "string", "name"),
        "cable_length_m": ("cable length (m)", "cable length", "length_m", "length (m)"),
        "start_x": ("start x (px)", "start x", "start_x"),
        "start_y": ("start y (px)", "start y", "start_y"),
    }
    for key, names in aliases.items():
        for name in names:
            if name in lower:
                mapping[key] = lower.index(name)
                break
    for level in _higher_levels(block):
        candidates = (
            level.label.strip().lower(),
            level.key.replace("_", " "),
            level.id.lower(),
        )
        for name in candidates:
            if name in lower:
                mapping[f"lvl:{level.id}"] = lower.index(name)
                break
        for suffix, field in (("max inputs", "inputs"), ("max current (a)", "current")):
            for prefix in (level.label.strip().lower(), level.key.replace("_", " ")):
                header = f"{prefix} {suffix}"
                if header in lower:
                    mapping[f"cap:{level.id}:{field}"] = lower.index(header)
                    break
    return mapping


def parse_connection_workbook(data: bytes, block: ItsPvBlock) -> dict[str, Any]:
    block = prepare_block(block)
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except (InvalidFileException, OSError) as exc:
        raise ValueError("Could not read that workbook.") from exc
    ws = wb[SHEET] if SHEET in wb.sheetnames else wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration as exc:
        raise ValueError("The workbook is empty.") from exc
    headers = [_norm(h) for h in header_row]
    cols = _col_map(headers, block)
    if "string_id" not in cols and "string_name" not in cols:
        raise ValueError("Missing a String ID or String name column.")

    names = _name_index(block)
    string_by_id = {s.id.lower(): s for s in block.strings}
    string_by_name = {s.name.strip().lower(): s for s in block.strings}
    higher = _higher_levels(block)
    parent_of: dict[str, str] = {}
    capacities: dict[str, ItsCapacityPatch] = {}
    errors: list[str] = []
    warnings: list[str] = []
    sample: list[dict[str, Any]] = []
    used_strings = 0
    assignments = 0

    for r_i, raw in enumerate(rows_iter, start=2):
        values = list(raw)
        if all(v is None or str(v).strip() == "" for v in values):
            continue
        sid_raw = _norm(values[cols["string_id"]]) if "string_id" in cols and cols["string_id"] < len(values) else ""
        sname_raw = _norm(values[cols["string_name"]]) if "string_name" in cols and cols["string_name"] < len(values) else ""
        string = string_by_id.get(sid_raw.lower()) or string_by_name.get(sname_raw.lower())
        if string is None:
            errors.append(f"Row {r_i}: unknown string “{sid_raw or sname_raw}”.")
            continue
        used_strings += 1
        chain_parent: Optional[str] = None
        sample_parents: dict[str, str] = {}
        prev_child = string.id
        for level in higher:
            col_key = f"lvl:{level.id}"
            token = ""
            if col_key in cols and cols[col_key] < len(values):
                token = _norm(values[cols[col_key]])
            if not token:
                warnings.append(f"Row {r_i}: {string.id} has no {level.label}.")
                break
            inst = names.get(token.lower())
            allowed = {item.id for item in instances_for_level(block, level)}
            if inst is None or inst.id not in allowed:
                errors.append(f"Row {r_i}: “{token}” is not a {level.label} on this plant.")
                break
            parent_of[prev_child] = inst.id
            assignments += 1
            sample_parents[level.id] = inst.id
            chain_parent = inst.id
            cap_in_key = f"cap:{level.id}:inputs"
            cap_i_key = f"cap:{level.id}:current"
            max_inputs = None
            max_current = None
            if cap_in_key in cols and cols[cap_in_key] < len(values) and values[cols[cap_in_key]] not in (None, ""):
                try:
                    max_inputs = int(float(values[cols[cap_in_key]]))
                except (TypeError, ValueError):
                    warnings.append(f"Row {r_i}: invalid max inputs for {level.label}.")
            if cap_i_key in cols and cols[cap_i_key] < len(values) and values[cols[cap_i_key]] not in (None, ""):
                try:
                    max_current = float(values[cols[cap_i_key]])
                except (TypeError, ValueError):
                    warnings.append(f"Row {r_i}: invalid max current for {level.label}.")
            if max_inputs is not None or max_current is not None:
                prev = capacities.get(inst.id)
                capacities[inst.id] = ItsCapacityPatch(
                    id=inst.id,
                    max_inputs=max_inputs if max_inputs is not None else (prev.max_inputs if prev else None),
                    max_current_a=max_current if max_current is not None else (prev.max_current_a if prev else None),
                )
            prev_child = inst.id
        if len(sample) < 8:
            sample.append({"string_id": string.id, "parents": sample_parents, "row": r_i})
        _ = chain_parent

    preview = {
        "rows": used_strings,
        "assignments": assignments,
        "errors": errors,
        "warnings": warnings,
        "sample": sample,
        "cable_metric": CABLE_METRIC,
    }
    return {
        "preview": preview,
        "parent_of": parent_of,
        "capacities": list(capacities.values()),
    }


def apply_parsed_connections(block: ItsPvBlock, parsed: dict[str, Any], mode: str) -> ItsPvBlock:
    return apply_connection_table(
        block,
        parsed.get("parent_of") or {},
        mode=mode,
        capacities=parsed.get("capacities") or [],
    )


def manhattan_polyline(x1: float, y1: float, x2: float, y2: float) -> list[tuple[float, float]]:
    """Axis-aligned cable path used on the canvas (same metric as length)."""
    return [(x1, y1), (x2, y1), (x2, y2)]


def connection_overlays(block: ItsPvBlock) -> list[dict[str, Any]]:
    block = prepare_block(block)
    parent_of = parent_of_map(block)
    by_item = {item.id: item for item in block.items}
    lines: list[dict[str, Any]] = []
    for child, parent in parent_of.items():
        p_item = by_item.get(parent)
        if p_item is None:
            continue
        x2, y2 = asset_anchor(p_item, block)
        child_item = by_item.get(child)
        if child_item:
            x1, y1 = asset_anchor(child_item, block)
        else:
            string = next((s for s in block.strings if s.id == child), None)
            if string is None or string.start_x is None or string.start_y is None:
                continue
            x1, y1 = string.start_x, string.start_y
        lines.append(
            {
                "from_id": child,
                "to_id": parent,
                "points": manhattan_polyline(x1, y1, x2, y2),
                "parent_id": parent,
            }
        )
    return lines
