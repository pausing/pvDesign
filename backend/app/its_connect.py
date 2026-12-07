"""Select-then-connect validation: hierarchy hop + capacity.

Grouping keeps a tracker's strings together (callers expand tracker ids first).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from app.its_design import (
    capacity_of,
    children_of,
    connection_levels,
    instances_for_level,
    is_string_level,
    level_of_instance,
    parent_of_map,
    subtree_current,
)
from app.its_trackers import list_trackers
from app.models import ItsPlacedItem, ItsPvBlock


@dataclass(frozen=True)
class ConnectPlan:
    child_ids: tuple[str, ...]
    parent_id: Optional[str]
    valid: bool
    reason: str
    used_inputs: int
    max_inputs: Optional[int]
    used_current: float
    max_current: Optional[float]
    over_capacity: bool
    string_count: int

    def as_dict(self) -> dict:
        return {
            "child_ids": list(self.child_ids),
            "parent_id": self.parent_id,
            "valid": self.valid,
            "reason": self.reason,
            "used_inputs": self.used_inputs,
            "max_inputs": self.max_inputs,
            "used_current": self.used_current,
            "max_current": self.max_current,
            "over_capacity": self.over_capacity,
            "string_count": self.string_count,
        }


def expand_selection(block: ItsPvBlock, ids: Iterable[str]) -> list[str]:
    """Trackers become their strings; other ids pass through. Tracker strings stay together."""
    by_tracker = {unit.id: unit for unit in list_trackers(block)}
    item_ids = {item.id for item in block.items}
    string_ids = {s.id for s in block.strings}
    out: list[str] = []
    seen: set[str] = set()
    for raw in ids:
        unit = by_tracker.get(raw)
        parts = list(unit.string_ids) if unit else [raw]
        if unit and not parts:
            continue
        for part in parts:
            if part in seen:
                continue
            if part not in item_ids and part not in string_ids and part not in by_tracker:
                continue
            seen.add(part)
            out.append(part)
    return out


def _stack_index(block: ItsPvBlock, asset_id: str) -> Optional[int]:
    level = level_of_instance(block, asset_id)
    if level is None:
        return None
    stack = connection_levels(block)
    for i, item in enumerate(stack):
        if item.id == level.id:
            return i
    return None


def compatible_parent(block: ItsPvBlock, child_id: str, parent_id: str) -> bool:
    ci = _stack_index(block, child_id)
    pi = _stack_index(block, parent_id)
    return ci is not None and pi is not None and pi == ci + 1


def valid_parents(block: ItsPvBlock, child_ids: Iterable[str]) -> list[ItsPlacedItem]:
    children = list(child_ids)
    if not children:
        return []
    stack = connection_levels(block)
    parent_ids: Optional[set[str]] = None
    for child in children:
        ci = _stack_index(block, child)
        if ci is None or ci + 1 >= len(stack):
            return []
        hop = {inst.id for inst in instances_for_level(block, stack[ci + 1]) if isinstance(inst, ItsPlacedItem)}
        parent_ids = hop if parent_ids is None else parent_ids & hop
        if not parent_ids:
            return []
    by_id = {item.id: item for item in block.items}
    return [by_id[i] for i in parent_ids if i in by_id]


def _string_count(block: ItsPvBlock, ids: Iterable[str]) -> int:
    strings = {s.id for s in block.strings}
    parent_of = parent_of_map(block)
    count = 0
    seen: set[str] = set()

    def walk(asset_id: str) -> None:
        if asset_id in seen:
            return
        seen.add(asset_id)
        if asset_id in strings:
            nonlocal count
            count += 1
            return
        for child, parent in parent_of.items():
            if parent == asset_id:
                walk(child)

    for item in ids:
        if item in strings:
            walk(item)
        else:
            walk(item)
    return count


def plan_connect(block: ItsPvBlock, selection: Iterable[str], parent_id: Optional[str]) -> ConnectPlan:
    children = expand_selection(block, selection)
    if not children:
        return ConnectPlan((), parent_id, False, "Select assets to connect.", 0, None, 0.0, None, False, 0)
    if parent_id is None:
        return ConnectPlan(
            tuple(children),
            None,
            True,
            "",
            0,
            None,
            0.0,
            None,
            False,
            _string_count(block, children),
        )
    parent = next((item for item in block.items if item.id == parent_id), None)
    if parent is None:
        return ConnectPlan(tuple(children), parent_id, False, "Unknown parent asset.", 0, None, 0.0, None, False, 0)
    compatible = [cid for cid in children if compatible_parent(block, cid, parent_id)]
    if not compatible:
        return ConnectPlan(
            tuple(children),
            parent_id,
            False,
            "Parent is not at the next hierarchy level for this selection.",
            0,
            None,
            0.0,
            None,
            False,
            _string_count(block, children),
        )
    cap_in, cap_i = capacity_of(block, parent)
    moving = set(compatible)
    existing = [cid for cid in children_of(block, parent.id) if cid not in moving]
    used_in = len(existing) + len(compatible)
    used_i = sum(subtree_current(block, cid) for cid in existing) + sum(subtree_current(block, cid) for cid in compatible)
    over = (cap_in is not None and used_in > cap_in) or (cap_i is not None and used_i > cap_i + 1e-6)
    reason = ""
    if over:
        parts = []
        if cap_in is not None and used_in > cap_in:
            parts.append(f"{used_in}/{cap_in} inputs")
        if cap_i is not None and used_i > cap_i + 1e-6:
            parts.append(f"{used_i:.1f}/{cap_i} A")
        reason = f"{parent.name} would exceed capacity ({', '.join(parts)})."
    return ConnectPlan(
        child_ids=tuple(compatible),
        parent_id=parent_id,
        valid=True,
        reason=reason,
        used_inputs=used_in,
        max_inputs=cap_in,
        used_current=used_i,
        max_current=cap_i,
        over_capacity=over,
        string_count=_string_count(block, compatible),
    )


def unconnected_ids(block: ItsPvBlock) -> list[str]:
    """Asset ids (trackers if all strings orphan, else boxes) with no parent at the next level."""
    stack = connection_levels(block)
    parent_of = parent_of_map(block)
    out: list[str] = []
    for index, level in enumerate(stack[:-1]):
        parent_level = stack[index + 1]
        parent_ids = {inst.id for inst in instances_for_level(block, parent_level)}
        if is_string_level(level):
            for unit in list_trackers(block):
                if not unit.string_ids:
                    out.append(unit.id)
                    continue
                if not all(parent_of.get(sid) in parent_ids for sid in unit.string_ids):
                    out.append(unit.id)
        else:
            for inst in instances_for_level(block, level):
                if parent_of.get(inst.id) not in parent_ids:
                    out.append(inst.id)
    return out
