"""Geometry and manual_table → Segment list. Nivel 2 = box → SB/ITS."""

from __future__ import annotations

from typing import Optional

from app.dc_study.factory import aggregate_segments, template_by_id
from app.dc_study.models import Alternative, CableLevel, DcStudy, Installation, Segment
from app.its_design import (
    asset_anchor,
    combiner_for_string,
    items_of,
    parent_of_map,
    prepare_block,
    recompute_string_starts,
)
from app.models import ItsPvBlock, ItsPlacedItem


def _level_spec(alt: Alternative, level: CableLevel):
    tmpl = template_by_id(alt.template_id)
    if not tmpl:
        return None
    return next((lv for lv in tmpl.levels if lv.level == level), None)


def _pick_section(alt: Alternative, level: CableLevel, default: float) -> float:
    spec = _level_spec(alt, level)
    if spec and spec.allowed_sections_mm2:
        return float(sorted(spec.allowed_sections_mm2)[-1])
    return default


def _pick_conductor(alt: Alternative, level: CableLevel, default: str) -> str:
    spec = _level_spec(alt, level)
    return spec.conductor if spec else default


def _pick_install(alt: Alternative, level: CableLevel) -> Installation:
    spec = _level_spec(alt, level)
    return spec.installation if spec else "aerial_messenger"


def _enabled(alt: Alternative, level: CableLevel) -> bool:
    spec = _level_spec(alt, level)
    if spec is None:
        return level in {"N1", "N2"}
    return spec.enabled


def geometry_segments(study: DcStudy, alternative: Alternative, block: ItsPvBlock) -> list[Segment]:
    working = prepare_block(block)
    if alternative.parent_of:
        working = working.model_copy(
            update={"assignments": working.assignments.model_copy(update={"parent_of": dict(alternative.parent_of)})}
        )
    working = recompute_string_starts(working)
    parent_of = parent_of_map(working)
    items = {i.id: i for i in working.items}
    cbs = items_of(working, "string_box")
    sbs = items_of(working, "sectioning_box")
    its_items = items_of(working, "its")
    its = its_items[0] if its_items else None
    segs: list[Segment] = []

    # N1: string → CB (or parent)
    if _enabled(alternative, "N1"):
        cond = _pick_conductor(alternative, "N1", "Al")
        sec = _pick_section(alternative, "N1", 10)
        inst = _pick_install(alternative, "N1")
        for string in sorted(working.strings, key=lambda s: s.id):
            box = combiner_for_string(working, string.id)
            if box is None:
                continue
            sx = string.start_x
            sy = string.start_y
            if sx is None or sy is None:
                continue
            length = string.cable_length_m
            if length is None:
                ax, ay = asset_anchor(box, working)
                length = abs(sx - ax) + abs(sy - ay)
            segs.append(
                Segment(
                    id=f"n1-{string.id}",
                    level="N1",
                    from_id=string.id,
                    to_id=box.id,
                    route_length_m=float(length),
                    poles=2,
                    parallel=1,
                    conductor=cond,  # type: ignore[arg-type]
                    section_mm2=sec,
                    installation=inst,
                    strings_downstream=1,
                    trench_group_id=box.id,
                )
            )

    def _downstream_strings(node_id: str) -> int:
        kids = [c for c, p in parent_of.items() if p == node_id]
        n = 0
        string_ids = {s.id for s in working.strings}
        for kid in kids:
            if kid in string_ids:
                n += 1
            else:
                n += _downstream_strings(kid)
        return n

    # N2: CB → SB or ITS
    if _enabled(alternative, "N2"):
        cond = _pick_conductor(alternative, "N2", "Al")
        sec = _pick_section(alternative, "N2", 500)
        inst = _pick_install(alternative, "N2")
        sb_ids = {s.id for s in sbs}
        for box in sorted(cbs, key=lambda b: b.id):
            parent = parent_of.get(box.id)
            dest: Optional[ItsPlacedItem] = None
            if parent and parent in items:
                dest = items[parent]
            elif its is not None:
                dest = its
            if dest is None:
                continue
            ax, ay = asset_anchor(box, working)
            length = abs(ax - asset_anchor(dest, working)[0]) + abs(ay - asset_anchor(dest, working)[1])
            n = _downstream_strings(box.id)
            segs.append(
                Segment(
                    id=f"n2-{box.id}",
                    level="N2",
                    from_id=box.id,
                    to_id=dest.id,
                    route_length_m=float(length),
                    poles=2,
                    parallel=1,
                    conductor=cond,  # type: ignore[arg-type]
                    section_mm2=sec,
                    installation=inst,
                    strings_downstream=n or 1,
                    trench_group_id=f"n2-{parent or dest.id}",
                )
            )

    # N3: SB → ITS
    if _enabled(alternative, "N3") and its is not None:
        cond = _pick_conductor(alternative, "N3", "Al")
        sec = _pick_section(alternative, "N3", 500)
        inst = _pick_install(alternative, "N3")
        for sb in sorted(sbs, key=lambda b: b.id):
            dest_id = parent_of.get(sb.id, its.id)
            dest = items.get(dest_id, its)
            ax, ay = asset_anchor(sb, working)
            dx, dy = asset_anchor(dest, working)
            length = abs(ax - dx) + abs(ay - dy)
            n = _downstream_strings(sb.id)
            segs.append(
                Segment(
                    id=f"n3-{sb.id}",
                    level="N3",
                    from_id=sb.id,
                    to_id=dest.id,
                    route_length_m=float(length),
                    poles=2,
                    parallel=1,
                    conductor=cond,  # type: ignore[arg-type]
                    section_mm2=sec,
                    installation=inst,
                    strings_downstream=n or 1,
                    trench_group_id="n3-its",
                )
            )
    return segs


def segments_for_alternative(study: DcStudy, alternative: Alternative, block: Optional[ItsPvBlock]) -> list[Segment]:
    if alternative.length_source == "geometry" and block is not None:
        return geometry_segments(study, alternative, block)
    if alternative.manual_segments:
        return list(alternative.manual_segments)
    return aggregate_segments(alternative.template_id)
