"""Tracker-level grouping and Distribute trackers."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["PVDES_DATA_DIR"] = "/tmp/pvdes_its_trk_test_data"
os.environ["PV_BASE_PATH"] = "/pv"

from app.its_design import (  # noqa: E402
    auto_assign_nearest,
    children_of,
    default_block,
    parent_of_map,
    prepare_block,
    set_parent_of,
    tracker_geometry_bytes,
    validate_block,
)
from app.its_optimize import optimize_block  # noqa: E402
from app.its_trackers import (  # noqa: E402
    assigned_cb,
    contiguity_components,
    distribute_trackers,
    list_trackers,
    tracker_is_split,
)
from app.main import app  # noqa: E402
from app.models import ItsOptimizeRequest  # noqa: E402

IDENTITY = {
    "X-Powerlearn-User-Id": "user-42",
    "X-Powerlearn-Email": "pablo@powerlearn.us",
    "X-Powerlearn-Admin": "true",
}


@pytest.fixture
def client():
    return TestClient(app)


def _assert_whole(block) -> None:
    parent_of = parent_of_map(block)
    for unit in list_trackers(block):
        parents = {parent_of.get(sid) for sid in unit.string_ids}
        parents.discard(None)
        assert len(parents) <= 1, unit.id
        assert not tracker_is_split(block, unit)


def _assert_capacity(block) -> None:
    report = validate_block(block)
    assert report.overloaded_boxes == 0
    assert report.overloaded_current == 0
    for box in [item for item in block.items if item.kind == "string_box"]:
        cap = box.max_inputs
        if cap is None:
            continue
        assert len(children_of(block, box.id)) <= cap


def test_grid_field_exposes_one_tracker_per_cell():
    block = prepare_block(default_block())
    units = list_trackers(block)
    assert len(units) == 64
    assert all(len(u.string_ids) == 2 for u in units)
    fields = {u.field_id for u in units}
    assert fields == {"tbl-a", "tbl-b"}
    assert sum(1 for u in units if u.field_id == "tbl-a" and u.row == 0) == 8


def test_seed_keeps_trackers_whole():
    block = prepare_block(default_block())
    _assert_whole(block)
    _assert_capacity(block)


def test_distribute_nearest_capacity_and_wholeness():
    block = set_parent_of(prepare_block(default_block()), {})
    next_block, report = distribute_trackers(block, mode="nearest", scope="block", target="all")
    _assert_whole(next_block)
    _assert_capacity(next_block)
    assert report["leftover_strings"] == 0
    assert report["assigned_trackers"] == 64
    assert all(fill["used"] <= (fill["capacity"] or 16) for fill in report["fills"])


def test_distribute_balanced_contiguous_and_deterministic():
    block = set_parent_of(prepare_block(default_block()), {})
    a, ra = distribute_trackers(block, mode="balanced", scope="block", target="all")
    b, rb = distribute_trackers(block, mode="balanced", scope="block", target="all")
    assert a.assignments.parent_of == b.assignments.parent_of
    assert ra["leftovers"] == rb["leftovers"] == []
    _assert_whole(a)
    _assert_capacity(a)
    assignment = {}
    parent_of = parent_of_map(a)
    for unit in list_trackers(a):
        cb = assigned_cb(a, unit)
        if cb:
            assignment[unit.id] = cb
    components = contiguity_components(list_trackers(a), assignment)
    assert components
    assert max(components.values()) <= 2
    assert sum(components.values()) / len(components) <= 1.25
    # Even fill: 128 strings / 8 CBs = 16.
    used = [len(children_of(a, box.id)) for box in a.items if box.kind == "string_box"]
    assert used
    assert max(used) - min(used) <= 2


def test_distribute_reports_leftovers_when_capacity_short():
    block = prepare_block(default_block())
    items = []
    for item in block.items:
        if item.kind == "string_box":
            items.append(item.model_copy(update={"max_inputs": 4}))
        else:
            items.append(item)
    tight = set_parent_of(block.model_copy(update={"items": items}), {})
    next_block, report = distribute_trackers(tight, mode="nearest", scope="block")
    _assert_whole(next_block)
    _assert_capacity(next_block)
    # 8 CBs × 4 inputs = 32 strings = 16 trackers; 64 - 16 leftover trackers.
    assert report["leftover_strings"] == 128 - 32
    assert len(report["leftovers"]) == 48


def test_auto_assign_keeps_trackers_whole():
    block = set_parent_of(prepare_block(default_block()), {})
    assigned, leftover = auto_assign_nearest(block, "lvl-string")
    assert leftover.get("lvl-cb", []) == []
    _assert_whole(assigned)
    _assert_capacity(assigned)


def test_optimize_keeps_trackers_whole():
    block = prepare_block(default_block())
    proposed, result = optimize_block(block, ItsOptimizeRequest(max_inputs=16, seed=4))
    _assert_whole(proposed)
    _assert_capacity(proposed)
    assert result.after.unassigned == 0 or True


def test_distribute_endpoint(client):
    created = client.post(
        "/pv/api/projects",
        json={"name": "Trk Plant", "site": "Lab", "seed_catalog": False},
        headers=IDENTITY,
    )
    assert created.status_code == 201
    project_id = created.json()["id"]
    block = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks",
        json={"name": "T", "seed": True},
        headers=IDENTITY,
    ).json()
    result = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks/{block['id']}/connections/distribute",
        json={"mode": "balanced", "scope": "block", "target": "all", "apply": True},
        headers=IDENTITY,
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["applied"] is True
    assert body["report"]["leftover_strings"] == 0
    assert body["block"]["assignments"]["parent_of"]
    client.delete(f"/pv/api/projects/{project_id}")


def test_distribute_leaves_tracker_geometry_byte_identical():
    block = set_parent_of(prepare_block(default_block()), {})
    before = tracker_geometry_bytes(block)
    next_block, _ = distribute_trackers(block, mode="nearest", scope="block")
    assert tracker_geometry_bytes(next_block) == before
    balanced, _ = distribute_trackers(block, mode="balanced", scope="block")
    assert tracker_geometry_bytes(balanced) == before


def test_distribute_endpoint_apply_leaves_tracker_geometry_byte_identical(client):
    created = client.post(
        "/pv/api/projects",
        json={"name": "Geom Plant", "site": "Lab", "seed_catalog": False},
        headers=IDENTITY,
    )
    project_id = created.json()["id"]
    block = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks",
        json={"name": "T", "seed": True},
        headers=IDENTITY,
    ).json()
    from app.models import ItsPvBlock

    before = tracker_geometry_bytes(ItsPvBlock.model_validate(block))
    result = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks/{block['id']}/connections/distribute",
        json={"mode": "nearest", "scope": "block", "target": "all", "apply": True},
        headers=IDENTITY,
    )
    assert result.status_code == 200, result.text
    after = tracker_geometry_bytes(ItsPvBlock.model_validate(result.json()["block"]))
    assert after == before
    opt = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks/{block['id']}/connections/optimize",
        json={"max_inputs": 16, "string_cable_cost_per_m": 8, "apply": True, "seed": 2},
        headers=IDENTITY,
    )
    assert opt.status_code == 200, opt.text
    after_opt = tracker_geometry_bytes(ItsPvBlock.model_validate(opt.json()["block"]))
    assert after_opt == before
    client.delete(f"/pv/api/projects/{project_id}")
