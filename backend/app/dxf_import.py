"""Parse DXF tracker layouts (ezdxf) into georeferenced plant geometry."""

from __future__ import annotations

import math
import os
import re
import tempfile
import time
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

import ezdxf
from ezdxf import recover
from ezdxf.entities import DXFEntity, Insert, Hatch, LWPolyline, Polyline, Text, MText
from ezdxf.lldxf.const import DXFStructureError

from app.geo import point_in_ring
from app.its_design import default_block, first_spec, items_of, prepare_block, sync_strings_from_tables
from app.its_orient import DEFAULT_NS_TOLERANCE_DEG, acad_to_north_cw, ns_deviation_deg
from app.models import (
    DxfLayerMapping,
    DxfPreviewRequest,
    GeoRing,
    GeoTracker,
    ItsAssetSpec,
    ItsDesign,
    ItsPlacedItem,
    ItsPvBlock,
    LayoutView,
    PlantCrs,
    Project,
)

MAX_DXF_BYTES = 50 * 1024 * 1024
_SESSION_TTL_S = 3600
_DXF_DIR = Path(os.environ.get("PVDES_DXF_DIR", tempfile.gettempdir())) / "pvdes_dxf"

INSUNITS_TO_M = {
    0: 1.0,
    1: 0.0254,
    2: 0.3048,
    3: 1609.344,
    4: 0.001,
    5: 0.01,
    6: 1.0,
    7: 1000.0,
    8: 2.54e-5,
    9: 2.54e-8,
    10: 9.144e-4,
    11: 1e-10,
    12: 1e-6,
    13: 1e-7,
    14: 1.0,
}

TYPE_STRINGS_RE = re.compile(r"(?i)(?:trk[_-]?)?(\d+)\s*[xX×]\s*(\d+)")
TINY_MAX_SIDE_M = 3.0
TINY_MAX_AREA_M2 = 6.0
TINY_COUNT_WARN = 40
_XREF_FLAG = 4


def _session_dir() -> Path:
    _DXF_DIR.mkdir(parents=True, exist_ok=True)
    return _DXF_DIR


def purge_old_sessions() -> None:
    root = _session_dir()
    now = time.time()
    for path in root.glob("*.dxf"):
        try:
            if now - path.stat().st_mtime > _SESSION_TTL_S:
                path.unlink(missing_ok=True)
                path.with_suffix(".meta").unlink(missing_ok=True)
        except OSError:
            pass


def reject_dwg(filename: str, head: bytes) -> Optional[str]:
    lower = (filename or "").lower()
    if lower.endswith(".dwg"):
        return "DWG is not supported. Save a copy as DXF in your CAD software, then upload that file."
    if head.startswith(b"AC10") or head.startswith(b"AC1"):
        return "This looks like a DWG file. Save as DXF (ASCII or binary DXF) and upload again."
    return None


def save_upload(data: bytes, filename: str) -> str:
    purge_old_sessions()
    token = uuid.uuid4().hex
    path = _session_dir() / f"{token}.dxf"
    path.write_bytes(data)
    meta = path.with_suffix(".meta")
    meta.write_text(filename or "layout.dxf", encoding="utf-8")
    return token


def session_path(token: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        raise ValueError("Invalid DXF session.")
    path = _session_dir() / f"{token}.dxf"
    if not path.is_file():
        raise ValueError("DXF session expired. Upload the file again.")
    return path


def session_filename(token: str) -> str:
    meta = _session_dir() / f"{token}.meta"
    if meta.is_file():
        return meta.read_text(encoding="utf-8").strip() or "layout.dxf"
    return "layout.dxf"


def open_dxf(path: Path):
    try:
        doc, auditor = recover.readfile(str(path))
        _ = auditor
        return doc
    except DXFStructureError as exc:
        raise ValueError(f"Could not parse DXF: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Could not parse DXF: {exc}") from exc


def unit_scale(doc) -> tuple[float, int]:
    try:
        code = int(doc.header.get("$INSUNITS", 0) or 0)
    except (TypeError, ValueError):
        code = 0
    return INSUNITS_TO_M.get(code, 1.0), code


def _layer_of(entity: DXFEntity) -> str:
    try:
        return str(entity.dxf.layer or "")
    except Exception:  # noqa: BLE001
        return ""


def _is_xref_block(doc, name: str) -> bool:
    try:
        layout = doc.blocks.get(name)
    except Exception:  # noqa: BLE001
        return False
    if layout is None:
        return False
    try:
        flags = int(layout.block.dxf.flags or 0)
    except Exception:  # noqa: BLE001
        flags = 0
    if flags & _XREF_FLAG:
        return True
    try:
        return bool(layout.block.is_xref)
    except Exception:  # noqa: BLE001
        return False


def _unique_pts(pts: list[tuple[float, float]], tol: float = 1e-6) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for x, y in pts:
        if out and abs(out[-1][0] - x) < tol and abs(out[-1][1] - y) < tol:
            continue
        out.append((x, y))
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < tol and abs(out[0][1] - out[-1][1]) < tol:
        out.pop()
    return out


def _polyline_points(entity: DXFEntity, scale: float) -> Optional[list[tuple[float, float]]]:
    pts: list[tuple[float, float]] = []
    try:
        if isinstance(entity, LWPolyline) or entity.dxftype() == "LWPOLYLINE":
            for p in entity.get_points("xy"):
                pts.append((float(p[0]) * scale, float(p[1]) * scale))
            closed = bool(entity.closed)
        elif isinstance(entity, Polyline) or entity.dxftype() == "POLYLINE":
            for v in entity.vertices:
                loc = v.dxf.location
                pts.append((float(loc.x) * scale, float(loc.y) * scale))
            closed = bool(entity.is_closed)
        else:
            return None
    except Exception:  # noqa: BLE001
        return None
    pts = _unique_pts(pts)
    if len(pts) < 3:
        return None
    if not closed and len(pts) >= 4:
        # Treat nearly-closed as closed
        if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) > 0.05:
            return None
    return pts


def _rect_from_ring(pts: list[tuple[float, float]]) -> Optional[tuple[float, float, float, float, float]]:
    """Return centre_x, centre_y, length, width, rotation_deg (long side = axis)."""
    if len(pts) < 4:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    # Longest edge
    best_len = -1.0
    best_i = 0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        ln = math.hypot(x1 - x0, y1 - y0)
        if ln > best_len:
            best_len = ln
            best_i = i
    x0, y0 = pts[best_i]
    x1, y1 = pts[(best_i + 1) % n]
    rot = math.degrees(math.atan2(y1 - y0, x1 - x0))
    # Width = max perpendicular span
    ang = math.atan2(y1 - y0, x1 - x0)
    c, s = math.cos(ang), math.sin(ang)
    locals_x = []
    locals_y = []
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    for x, y in pts:
        dx, dy = x - cx, y - cy
        locals_x.append(dx * c + dy * s)
        locals_y.append(-dx * s + dy * c)
    length = max(locals_x) - min(locals_x)
    width = max(locals_y) - min(locals_y)
    if length < 1e-6 or width < 1e-6:
        return None
    if width > length:
        length, width = width, length
        rot += 90.0
    return cx, cy, length, width, rot % 360.0


def _block_local_size(doc, name: str, seen: Optional[set[str]] = None) -> tuple[float, float]:
    seen = seen or set()
    if name in seen:
        return 0.0, 0.0
    seen.add(name)
    try:
        layout = doc.blocks.get(name)
    except Exception:  # noqa: BLE001
        return 0.0, 0.0
    if layout is None:
        return 0.0, 0.0
    min_x = min_y = math.inf
    max_x = max_y = -math.inf

    def add_pt(x: float, y: float) -> None:
        nonlocal min_x, min_y, max_x, max_y
        min_x = min(min_x, x)
        min_y = min(min_y, y)
        max_x = max(max_x, x)
        max_y = max(max_y, y)

    for entity in layout:
        dtype = entity.dxftype()
        if dtype == "INSERT":
            try:
                ix = float(entity.dxf.insert.x)
                iy = float(entity.dxf.insert.y)
                sx = float(entity.dxf.xscale or 1.0)
                sy = float(entity.dxf.yscale or 1.0)
                rot = math.radians(float(entity.dxf.rotation or 0.0))
                child = str(entity.dxf.name)
                cw, ch = _block_local_size(doc, child, seen)
                hw, hh = abs(cw * sx) / 2.0, abs(ch * sy) / 2.0
                c, s = math.cos(rot), math.sin(rot)
                for dx in (-hw, hw):
                    for dy in (-hh, hh):
                        add_pt(ix + dx * c - dy * s, iy + dx * s + dy * c)
            except Exception:  # noqa: BLE001
                continue
        elif dtype in ("LWPOLYLINE", "POLYLINE"):
            pts = _polyline_points(entity, 1.0)
            if pts:
                for x, y in pts:
                    add_pt(x, y)
        elif dtype in ("LINE",):
            try:
                add_pt(float(entity.dxf.start.x), float(entity.dxf.start.y))
                add_pt(float(entity.dxf.end.x), float(entity.dxf.end.y))
            except Exception:  # noqa: BLE001
                continue
        elif dtype in ("CIRCLE", "ARC"):
            try:
                cx, cy = float(entity.dxf.center.x), float(entity.dxf.center.y)
                r = float(entity.dxf.radius or 0)
                add_pt(cx - r, cy - r)
                add_pt(cx + r, cy + r)
            except Exception:  # noqa: BLE001
                continue
    if min_x is math.inf:
        return 0.0, 0.0
    return max(0.0, max_x - min_x), max(0.0, max_y - min_y)


def _attrib_map(insert: Insert) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        attribs = insert.attribs
    except Exception:  # noqa: BLE001
        attribs = []
    for attrib in attribs:
        try:
            tag = str(attrib.dxf.tag or "").strip().upper()
            text = str(attrib.dxf.text or "").strip()
            if tag:
                out[tag] = text
        except Exception:  # noqa: BLE001
            continue
    return out


def strings_from_type_name(name: str) -> Optional[int]:
    match = TYPE_STRINGS_RE.search(name or "")
    if not match:
        return None
    try:
        return max(1, int(match.group(1)))
    except ValueError:
        return None


def _text_content(entity: DXFEntity) -> str:
    try:
        if isinstance(entity, MText) or entity.dxftype() == "MTEXT":
            return str(entity.plain_text() or entity.text or "").strip()
        if isinstance(entity, Text) or entity.dxftype() == "TEXT":
            return str(entity.dxf.text or "").strip()
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _text_insert(entity: DXFEntity, scale: float) -> Optional[tuple[float, float]]:
    try:
        if entity.dxftype() == "MTEXT":
            p = entity.dxf.insert
            return float(p.x) * scale, float(p.y) * scale
        if entity.dxftype() == "TEXT":
            p = entity.dxf.insert
            return float(p.x) * scale, float(p.y) * scale
    except Exception:  # noqa: BLE001
        return None
    return None


def inspect_doc(doc, filename: str) -> dict[str, Any]:
    scale, insunits = unit_scale(doc)
    layers: dict[str, int] = defaultdict(int)
    block_names: dict[str, int] = defaultdict(int)
    warnings: list[str] = []
    hatch_n = 0
    xref_names: list[str] = []
    tiny_n = 0
    tracker_layer_ents = 0
    min_x = min_y = math.inf
    max_x = max_y = -math.inf

    def add_pt(x: float, y: float) -> None:
        nonlocal min_x, min_y, max_x, max_y
        min_x = min(min_x, x)
        min_y = min(min_y, y)
        max_x = max(max_x, x)
        max_y = max(max_y, y)

    msp = doc.modelspace()
    for entity in msp:
        layer = _layer_of(entity)
        layers[layer] += 1
        dtype = entity.dxftype()
        if dtype == "HATCH" or isinstance(entity, Hatch):
            hatch_n += 1
        if dtype == "INSERT":
            name = str(entity.dxf.name or "")
            block_names[name] += 1
            if _is_xref_block(doc, name):
                xref_names.append(name)
            try:
                ins = entity.dxf.insert
                add_pt(float(ins.x) * scale, float(ins.y) * scale)
            except Exception:  # noqa: BLE001
                pass
            if layer.upper() == "PV_TRACKERS":
                tracker_layer_ents += 1
        elif dtype in ("LWPOLYLINE", "POLYLINE"):
            pts = _polyline_points(entity, scale)
            if pts:
                rect = _rect_from_ring(pts)
                if rect:
                    _cx, _cy, length, width, _rot = rect
                    add_pt(min(p[0] for p in pts), min(p[1] for p in pts))
                    add_pt(max(p[0] for p in pts), max(p[1] for p in pts))
                    if max(length, width) < TINY_MAX_SIDE_M and length * width < TINY_MAX_AREA_M2:
                        tiny_n += 1
                if layer.upper() == "PV_TRACKERS":
                    tracker_layer_ents += 1
        elif dtype in ("LINE", "TEXT", "MTEXT", "CIRCLE"):
            try:
                if hasattr(entity.dxf, "insert"):
                    p = entity.dxf.insert
                    add_pt(float(p.x) * scale, float(p.y) * scale)
            except Exception:  # noqa: BLE001
                pass

    if hatch_n:
        warnings.append(f"{hatch_n} hatch(es) found and ignored. Export trackers as block inserts or closed polylines.")
    if xref_names:
        unique = sorted(set(xref_names))
        warnings.append(
            "Unbound or attached xref(s): "
            + ", ".join(unique)
            + ". Bind or explode xrefs into this drawing before import."
        )
    if tiny_n >= TINY_COUNT_WARN:
        warnings.append(
            f"{tiny_n} tiny rectangles look like exploded module geometry. "
            "Use one entity per tracker (block INSERT or table outline), not individual modules."
        )

    bbox = None
    if min_x is not math.inf:
        bbox = {"min_x": min_x, "min_y": min_y, "max_x": max_x, "max_y": max_y}

    return {
        "filename": filename,
        "insunits": insunits,
        "unit_scale": scale,
        "layers": [{"name": name, "count": layers[name]} for name in sorted(layers)],
        "block_names": [
            {"name": name, "count": block_names[name], "strings_guess": strings_from_type_name(name)}
            for name in sorted(block_names)
        ],
        "tracker_candidates": tracker_layer_ents,
        "bbox": bbox,
        "warnings": warnings,
        "suggested_mapping": {
            "tracker_layer": "PV_TRACKERS" if any(n.upper() == "PV_TRACKERS" for n in layers) else (next(iter(sorted(layers)), "PV_TRACKERS")),
            "block_layer": "PV_BLOCKS" if any(n.upper() == "PV_BLOCKS" for n in layers) else "PV_BLOCKS",
            "cb_layer": "PV_CB" if any(n.upper() == "PV_CB" for n in layers) else "PV_CB",
            "its_layer": "PV_ITS" if any(n.upper() == "PV_ITS" for n in layers) else "PV_ITS",
        },
        "strings_by_type": {
            name: strings_from_type_name(name) or 2 for name in sorted(block_names) if strings_from_type_name(name)
        },
    }


def _collect_trackers(
    doc,
    scale: float,
    mapping: DxfLayerMapping,
    strings_by_type: dict[str, int],
    default_strings: int,
    default_length_m: float,
    default_width_m: float,
) -> tuple[list[dict[str, Any]], list[str], int]:
    warnings: list[str] = []
    trackers: list[dict[str, Any]] = []
    tiny_n = 0
    msp = doc.modelspace()
    tlayer = mapping.tracker_layer.strip()
    for entity in msp:
        if _layer_of(entity).upper() != tlayer.upper():
            continue
        dtype = entity.dxftype()
        if dtype == "INSERT":
            name = str(entity.dxf.name or "")
            if _is_xref_block(doc, name):
                warnings.append(f"Skipped xref INSERT “{name}” on {tlayer}.")
                continue
            try:
                ins = entity.dxf.insert
                cx, cy = float(ins.x) * scale, float(ins.y) * scale
                rot = float(entity.dxf.rotation or 0.0)
                sx = abs(float(entity.dxf.xscale or 1.0))
                sy = abs(float(entity.dxf.yscale or 1.0))
            except Exception:  # noqa: BLE001
                continue
            lw, lh = _block_local_size(doc, name)
            length = max(lw * sx, lh * sy) * scale
            width = min(lw * sx, lh * sy) * scale if (lw * sx and lh * sy) else 0.0
            if lh * sy > lw * sx + 1e-9:
                rot = (rot + 90.0) % 360.0
            if length < 0.2:
                length = default_length_m
            if width < 0.05:
                width = default_width_m
            attribs = _attrib_map(entity)
            n_str = None
            if "STRINGS" in attribs:
                try:
                    n_str = max(1, int(float(attribs["STRINGS"])))
                except (TypeError, ValueError):
                    n_str = None
            if n_str is None:
                n_str = strings_by_type.get(name) or strings_from_type_name(name) or default_strings
            handle = ""
            try:
                handle = str(entity.dxf.handle)
            except Exception:  # noqa: BLE001
                handle = uuid.uuid4().hex[:8]
            source_id = attribs.get("TRACKER_ID") or handle
            trackers.append(
                {
                    "source_id": source_id,
                    "type": name,
                    "x": cx,
                    "y": cy,
                    "rotation_deg": rot % 360.0,
                    "length_m": length,
                    "width_m": width,
                    "strings": n_str,
                    "kind": "insert",
                }
            )
        elif dtype in ("LWPOLYLINE", "POLYLINE"):
            pts = _polyline_points(entity, scale)
            if not pts:
                continue
            rect = _rect_from_ring(pts)
            if not rect:
                continue
            cx, cy, length, width, rot = rect
            if max(length, width) < TINY_MAX_SIDE_M and length * width < TINY_MAX_AREA_M2:
                tiny_n += 1
                continue
            handle = ""
            try:
                handle = str(entity.dxf.handle)
            except Exception:  # noqa: BLE001
                handle = uuid.uuid4().hex[:8]
            n_str = strings_by_type.get("POLYLINE") or default_strings
            trackers.append(
                {
                    "source_id": handle,
                    "type": "POLYLINE",
                    "x": cx,
                    "y": cy,
                    "rotation_deg": rot,
                    "length_m": length,
                    "width_m": width,
                    "strings": n_str,
                    "kind": "polyline",
                }
            )
    if tiny_n >= TINY_COUNT_WARN:
        warnings.append(
            f"Ignored {tiny_n} tiny rectangles on {tlayer} (likely exploded modules). "
            "One entity per tracker is required."
        )
    elif tiny_n:
        warnings.append(f"Ignored {tiny_n} tiny rectangle(s) on {tlayer}.")
    off_ns = 0
    for tr in trackers:
        tr["rotation_deg"] = acad_to_north_cw(float(tr.get("rotation_deg") or 0.0))
        dev = ns_deviation_deg(tr["rotation_deg"])
        if dev > DEFAULT_NS_TOLERANCE_DEG:
            off_ns += 1
            if off_ns <= 8:
                warnings.append(
                    f"Tracker {tr.get('type') or tr.get('source_id')} axis is {dev:.1f}° from N-S "
                    "(app rotation 0 = north-south, clockwise from north; DXF AutoCAD angles are converted on import)."
                )
    if off_ns > 8:
        warnings.append(f"{off_ns - 8} more tracker(s) deviate more than {DEFAULT_NS_TOLERANCE_DEG:g}° from N-S.")
    return trackers, warnings, tiny_n


def _collect_boundaries(doc, scale: float, mapping: DxfLayerMapping) -> tuple[list[dict[str, Any]], list[tuple[str, float, float]]]:
    msp = doc.modelspace()
    blayer = mapping.block_layer.strip()
    rings: list[dict[str, Any]] = []
    labels: list[tuple[str, float, float]] = []
    for entity in msp:
        layer = _layer_of(entity)
        if layer.upper() != blayer.upper():
            continue
        dtype = entity.dxftype()
        if dtype in ("LWPOLYLINE", "POLYLINE"):
            pts = _polyline_points(entity, scale)
            if pts and len(pts) >= 3:
                handle = str(getattr(entity.dxf, "handle", uuid.uuid4().hex[:8]))
                rings.append({"id": handle, "name": "", "ring": pts})
        elif dtype in ("TEXT", "MTEXT"):
            text = _text_content(entity)
            pos = _text_insert(entity, scale)
            if text and pos:
                labels.append((text, pos[0], pos[1]))
        elif dtype == "INSERT":
            attribs = _attrib_map(entity)
            bid = attribs.get("BLOCK_ID") or attribs.get("ID") or attribs.get("NAME")
            try:
                ins = entity.dxf.insert
                px, py = float(ins.x) * scale, float(ins.y) * scale
            except Exception:  # noqa: BLE001
                continue
            if bid:
                labels.append((bid, px, py))
    for ring in rings:
        for text, x, y in labels:
            if point_in_ring(x, y, ring["ring"]):
                ring["name"] = text
                break
        if not ring["name"]:
            ring["name"] = f"PV block {ring['id'][-4:]}"
    return rings, labels


def _collect_boxes(doc, scale: float, layer: str, kind: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not layer:
        return out
    msp = doc.modelspace()
    for entity in msp:
        if _layer_of(entity).upper() != layer.strip().upper():
            continue
        if entity.dxftype() != "INSERT":
            continue
        try:
            ins = entity.dxf.insert
            x, y = float(ins.x) * scale, float(ins.y) * scale
            name = str(entity.dxf.name or kind)
        except Exception:  # noqa: BLE001
            continue
        attribs = _attrib_map(entity)
        out.append(
            {
                "kind": kind,
                "x": x,
                "y": y,
                "name": attribs.get("NAME") or attribs.get("ID") or name,
                "type": name,
            }
        )
    return out


def build_preview(doc, req: DxfPreviewRequest, filename: str) -> dict[str, Any]:
    scale, insunits = unit_scale(doc)
    inspect = inspect_doc(doc, filename)
    trackers, twarns, _tiny = _collect_trackers(
        doc,
        scale,
        req.mapping,
        req.strings_by_type,
        req.default_strings,
        req.default_length_m,
        req.default_width_m,
    )
    rings, _labels = _collect_boundaries(doc, scale, req.mapping)
    boxes = _collect_boxes(doc, scale, req.mapping.cb_layer, "string_box") if req.import_boxes else []
    its = _collect_boxes(doc, scale, req.mapping.its_layer, "its") if req.import_boxes else []

    for ring in rings:
        for tr in trackers:
            if point_in_ring(tr["x"], tr["y"], ring["ring"]):
                tr["pv_block_name"] = ring["name"]
                tr["pv_block_source"] = ring["id"]

    by_type: dict[str, dict[str, Any]] = {}
    for tr in trackers:
        bucket = by_type.setdefault(tr["type"], {"type": tr["type"], "count": 0, "strings": 0})
        bucket["count"] += 1
        bucket["strings"] += int(tr["strings"])

    by_block: dict[str, dict[str, Any]] = {}
    for tr in trackers:
        key = tr.get("pv_block_name") or "(unassigned)"
        bucket = by_block.setdefault(key, {"name": key, "trackers": 0, "strings": 0})
        bucket["trackers"] += 1
        bucket["strings"] += int(tr["strings"])

    xs = [t["x"] for t in trackers] or [0.0]
    ys = [t["y"] for t in trackers] or [0.0]
    origin_x, origin_y = min(xs), min(ys)

    warnings = list(inspect["warnings"]) + twarns
    if not trackers:
        warnings.append(
            f"No trackers found on layer “{req.mapping.tracker_layer}”. "
            "Map the tracker layer in the dialog, or use block INSERTs / closed rectangles."
        )
    if inspect["insunits"] in (0,) and trackers:
        warnings.append("$INSUNITS is unset or unitless; coordinates are treated as metres.")

    return {
        "filename": filename,
        "epsg": req.epsg,
        "insunits": insunits,
        "unit_scale": scale,
        "origin_x": origin_x,
        "origin_y": origin_y,
        "tracker_count": len(trackers),
        "strings_total": sum(int(t["strings"]) for t in trackers),
        "by_type": sorted(by_type.values(), key=lambda r: r["type"]),
        "by_pv_block": sorted(by_block.values(), key=lambda r: r["name"]),
        "cb_count": len(boxes),
        "its_count": len(its),
        "pv_block_count": len(rings),
        "warnings": warnings,
        "trackers": trackers,
        "boundaries": rings,
        "boxes": boxes,
        "its": its,
        "bbox": inspect["bbox"],
    }


def _to_local(x: float, y: float, origin_x: float, origin_y: float) -> tuple[float, float]:
    return x - origin_x, y - origin_y


def apply_preview_to_project(project: Project, preview: dict[str, Any], req: DxfPreviewRequest) -> Project:
    origin_x = float(preview["origin_x"])
    origin_y = float(preview["origin_y"])
    project.crs = PlantCrs(epsg=req.epsg, origin_x=origin_x, origin_y=origin_y)

    if project.its_design is None:
        project.its_design = ItsDesign()
    blocks = list(project.its_design.blocks)
    current = None
    if req.block_id:
        current = next((b for b in blocks if b.id == req.block_id), None)
    if current is None:
        current = blocks[0] if blocks else None
    if current is None:
        current = default_block(name="PV block 1")
        blocks.append(current)

    # Group trackers
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unassigned: list[dict[str, Any]] = []
    for tr in preview["trackers"]:
        if req.current_block_only:
            unassigned.append(tr)
            continue
        key = tr.get("pv_block_source")
        if key:
            grouped[str(key)].append(tr)
        else:
            unassigned.append(tr)

    bound_by_source = {b["id"]: b for b in preview["boundaries"]}

    def ensure_block(source_id: Optional[str], name: str) -> ItsPvBlock:
        if source_id:
            found = next((b for b in blocks if b.notes.startswith(f"dxf:{source_id}")), None)
            if found is None:
                found = next((b for b in blocks if b.name == name), None)
            if found is not None:
                return found
        block = default_block(name=name)
        block.items = [item for item in block.items if item.kind != "table"]
        block.strings = []
        if source_id:
            block.notes = f"dxf:{source_id}"
        blocks.append(block)
        return block

    def write_trackers_fixed(block: ItsPvBlock, rows: list[dict[str, Any]], boundary: Optional[dict[str, Any]]) -> ItsPvBlock:
        geos: list[GeoTracker] = []
        for index, tr in enumerate(rows, start=1):
            lx, ly = _to_local(tr["x"], tr["y"], origin_x, origin_y)
            raw_id = str(tr.get("source_id") or f"{index:04d}")
            tid = f"geo-{raw_id}"
            geos.append(
                GeoTracker(
                    id=tid,
                    type=str(tr.get("type") or ""),
                    x=lx,
                    y=ly,
                    rotation_deg=float(tr.get("rotation_deg") or 0),
                    length_m=float(tr.get("length_m") or req.default_length_m),
                    width_m=float(tr.get("width_m") or req.default_width_m),
                    strings=max(1, int(tr.get("strings") or req.default_strings)),
                    pv_block_id=block.id,
                    source_id=raw_id,
                )
            )
        ring: list[GeoRing] = []
        if boundary:
            ring = [GeoRing(x=px - origin_x, y=py - origin_y) for px, py in boundary["ring"]]
        drop_kinds = {"table", "sectioning_box"}
        if req.import_boxes:
            drop_kinds.update({"string_box", "its"})
        items = [item for item in block.items if item.kind not in drop_kinds]
        catalog = list(block.catalog)
        types = sorted({g.type for g in geos if g.type})
        existing_models = {spec.model for spec in catalog if spec.kind == "tracker"}
        for tname in types:
            if tname in existing_models:
                continue
            sample = next((g for g in geos if g.type == tname), None)
            catalog.append(
                ItsAssetSpec(
                    id=f"trk-{uuid.uuid4().hex[:8]}",
                    name=tname,
                    kind="tracker",
                    model=tname,
                    strings_per_tracker=sample.strings if sample else req.default_strings,
                    table_length_m=sample.length_m if sample else req.default_length_m,
                    table_width_m=sample.width_m if sample else req.default_width_m,
                )
            )
        xs = [g.x for g in geos] or [0.0]
        ys = [g.y for g in geos] or [0.0]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        span_x = max(max_x - min_x, 8.0)
        span_y = max(max_y - min_y, 8.0)
        zoom = min(8.0, max(0.15, min(820.0 / span_x, 480.0 / span_y)))
        cx, cy = (min_x + max_x) / 2.0, (min_y + max_y) / 2.0
        view = LayoutView(x=450.0 - zoom * cx, y=280.0 + zoom * cy, zoom=zoom)
        hier = block.hierarchy
        electrical = []
        for level in hier.electrical_levels:
            if level.key == "sectioning_box" and not any(i.kind == "sectioning_box" for i in items):
                electrical.append(level.model_copy(update={"enabled": False, "count": 0}))
            else:
                electrical.append(level)
        hier = hier.model_copy(update={"electrical_levels": electrical, "sectioning_box_count": 0})
        return block.model_copy(
            update={
                "catalog": catalog,
                "items": items,
                "geo_trackers": geos,
                "geo_boundary": ring,
                "view": view,
                "hierarchy": hier,
                "rotation_north_cw": True,
            }
        )

    updated_ids: set[str] = set()

    if req.current_block_only:
        current = write_trackers_fixed(current, preview["trackers"], None)
        current = _maybe_import_boxes(current, preview, origin_x, origin_y, req)
        current = sync_strings_from_tables(current)
        blocks = [current if b.id == current.id else b for b in blocks]
        if current.id not in {b.id for b in blocks}:
            blocks.append(current)
        updated_ids.add(current.id)
    else:
        for source_id, rows in grouped.items():
            boundary = bound_by_source.get(source_id)
            name = boundary["name"] if boundary else f"PV block {source_id[-4:]}"
            block = ensure_block(source_id, name)
            block = write_trackers_fixed(block, rows, boundary)
            block = _maybe_import_boxes(block, preview, origin_x, origin_y, req, only_inside=boundary)
            block = sync_strings_from_tables(block)
            blocks = [block if b.id == block.id else b for b in blocks]
            updated_ids.add(block.id)
        if unassigned:
            current = write_trackers_fixed(current, unassigned, None)
            current = _maybe_import_boxes(current, preview, origin_x, origin_y, req)
            current = sync_strings_from_tables(current)
            blocks = [current if b.id == current.id else b for b in blocks]
            updated_ids.add(current.id)

    project.its_design = ItsDesign(blocks=[prepare_block(b) for b in blocks])
    return project


def _maybe_import_boxes(
    block: ItsPvBlock,
    preview: dict[str, Any],
    origin_x: float,
    origin_y: float,
    req: DxfPreviewRequest,
    only_inside: Optional[dict[str, Any]] = None,
) -> ItsPvBlock:
    if not req.import_boxes:
        return block
    previous_its = [item for item in block.items if item.kind == "its"]
    items = [item for item in block.items if item.kind not in ("string_box", "its")]
    box_spec = first_spec(block, "string_box")
    its_spec = first_spec(block, "its")

    def inside(x: float, y: float) -> bool:
        if not only_inside:
            return True
        return point_in_ring(x, y, only_inside["ring"])

    for index, box in enumerate(preview.get("boxes") or [], start=1):
        if not inside(box["x"], box["y"]):
            continue
        lx, ly = _to_local(box["x"], box["y"], origin_x, origin_y)
        items.append(
            ItsPlacedItem(
                id=f"dxf-cb-{index:03d}-{uuid.uuid4().hex[:4]}",
                name=str(box.get("name") or f"CB {index:02d}"),
                kind="string_box",
                spec_id=box_spec.id if box_spec else None,
                x=lx,
                y=ly,
                level_id="lvl-cb",
                sort_order=index,
            )
        )
    for index, skid in enumerate(preview.get("its") or [], start=1):
        if not inside(skid["x"], skid["y"]):
            continue
        lx, ly = _to_local(skid["x"], skid["y"], origin_x, origin_y)
        items.append(
            ItsPlacedItem(
                id=f"dxf-its-{index:03d}-{uuid.uuid4().hex[:4]}",
                name=str(skid.get("name") or f"ITS {index:02d}"),
                kind="its",
                spec_id=its_spec.id if its_spec else None,
                x=lx,
                y=ly,
                level_id="lvl-skid",
                sort_order=index,
            )
        )
    if not any(item.kind == "its" for item in items) and previous_its:
        skid = previous_its[0]
        xs = [t.x for t in block.geo_trackers] or [0.0]
        ys = [t.y for t in block.geo_trackers] or [0.0]
        items.append(
            skid.model_copy(update={"x": max(xs) + 20.0, "y": min(ys) - 15.0})
        )
    return block.model_copy(update={"items": items})
