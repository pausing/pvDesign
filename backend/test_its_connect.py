from app.its_connect import compatible_parent, expand_selection, plan_connect, unconnected_ids, valid_parents
from app.its_design import default_block, parent_of_map, prepare_block, set_parent_of
from app.its_trackers import list_trackers


def test_expand_keeps_tracker_strings_together():
    block = prepare_block(default_block())
    unit = next(t for t in list_trackers(block) if t.string_ids)
    kids = expand_selection(block, [unit.id])
    assert set(kids) == set(unit.string_ids)
    assert len(kids) == len(unit.string_ids)


def test_valid_parents_are_next_level_only():
    block = prepare_block(default_block())
    unit = list_trackers(block)[0]
    strings = expand_selection(block, [unit.id])
    parents = valid_parents(block, strings)
    kinds = {p.kind for p in parents}
    assert kinds == {"string_box"}
    skids = [p for p in parents if p.kind == "its"]
    assert skids == []


def test_incompatible_parent_rejected():
    block = prepare_block(default_block())
    unit = list_trackers(block)[0]
    skid = next(i for i in block.items if i.kind == "its")
    plan = plan_connect(block, [unit.id], skid.id)
    assert plan.valid is False
    assert "next hierarchy" in plan.reason


def test_capacity_over_flag_and_live_inputs():
    block = prepare_block(default_block())
    boxes = [i for i in block.items if i.kind == "string_box"]
    tight = boxes[0].model_copy(update={"max_inputs": 2})
    items = [tight if i.id == tight.id else i for i in block.items]
    block = block.model_copy(update={"items": items})
    units = [t for t in list_trackers(block) if t.string_ids][:3]
    plan = plan_connect(block, [u.id for u in units], tight.id)
    assert plan.valid is True
    assert plan.over_capacity is True
    assert plan.used_inputs > 2
    assert plan.max_inputs == 2


def test_compatible_hops_follow_hierarchy():
    block = prepare_block(default_block())
    box = next(i for i in block.items if i.kind == "string_box")
    sb = next(i for i in block.items if i.kind == "sectioning_box")
    skid = next(i for i in block.items if i.kind == "its")
    assert compatible_parent(block, box.id, sb.id)
    assert not compatible_parent(block, box.id, skid.id)
    assert compatible_parent(block, sb.id, skid.id)
    plan = plan_connect(block, [box.id], sb.id)
    assert plan.valid is True
    skip = plan_connect(block, [box.id], skid.id)
    assert skip.valid is False


def test_disconnect_plan_and_unconnected():
    block = prepare_block(default_block())
    parent_of = parent_of_map(block)
    unit = list_trackers(block)[0]
    parent_of = {k: v for k, v in parent_of.items() if k not in unit.string_ids}
    block = set_parent_of(block, parent_of)
    orphans = unconnected_ids(block)
    assert unit.id in orphans
    plan = plan_connect(block, [unit.id], None)
    assert plan.valid is True
    assert plan.parent_id is None
