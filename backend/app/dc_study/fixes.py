"""Auto-fixes for Estudio DC lint items."""

from __future__ import annotations

from collections import Counter

from app.its_design import (
    asset_anchor,
    combiner_for_string,
    items_of,
    parent_of_map,
    prepare_block,
    recompute_string_starts,
    set_parent_of,
)
from app.models import ItsPvBlock


def assign_orphan_strings(block: ItsPvBlock) -> ItsPvBlock:
    """Assign orphan strings to the nearest combiner with remaining input slots.

    Does not move already assigned strings or tracker geometry. Current ratings
    that are null are ignored (BOX_RATING_MISSING).
    """
    block = recompute_string_starts(prepare_block(block))
    parent_of = dict(parent_of_map(block))
    boxes = list(items_of(block, "string_box"))
    if not boxes:
        return block
    used = Counter()
    for s in block.strings:
        box = combiner_for_string(block, s.id)
        if box is not None:
            used[box.id] += 1

    def cap(box) -> int:
        if box.max_inputs is not None:
            return int(box.max_inputs)
        spec = next((sp for sp in block.catalog if sp.id == box.spec_id), None)
        if spec and spec.inputs:
            return int(spec.inputs)
        return 16

    orphans = [s for s in block.strings if combiner_for_string(block, s.id) is None]
    for string in sorted(orphans, key=lambda s: s.id):
        sx = string.start_x
        sy = string.start_y
        if sx is None or sy is None:
            sx, sy = 0.0, 0.0
        ranked = sorted(
            boxes,
            key=lambda box: (
                abs(sx - asset_anchor(box, block)[0]) + abs(sy - asset_anchor(box, block)[1]),
                box.name,
                box.id,
            ),
        )
        for box in ranked:
            if used[box.id] < cap(box):
                parent_of[string.id] = box.id
                used[box.id] += 1
                break
    return set_parent_of(block, parent_of)
