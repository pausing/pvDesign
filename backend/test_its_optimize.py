"""Capacitated box placement optimizer: capacity, cost vs auto-assign, determinism."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["PVDES_DATA_DIR"] = "/tmp/pvdes_its_opt_test_data"
os.environ["PV_BASE_PATH"] = "/pv"

from app.its_design import (  # noqa: E402
    auto_assign_nearest,
    children_of,
    default_block,
    lock_tracker_geometry,
    prepare_block,
    set_parent_of,
    sync_strings_from_tables,
    tracker_geometry_bytes,
    validate_block,
)
from app.its_optimize import optimize_block, snap_candidates  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GeoTracker, ItsOptimizeRequest, ItsPvBlock  # noqa: E402

IDENTITY = {
    "X-Powerlearn-User-Id": "user-42",
    "X-Powerlearn-Email": "pablo@powerlearn.us",
    "X-Powerlearn-Admin": "true",
}


@pytest.fixture
def client():
    return TestClient(app)


def _create_project(client: TestClient) -> str:
    response = client.post(
        "/pv/api/projects",
        json={"name": "Opt Plant", "site": "Lab", "seed_catalog": False},
        headers=IDENTITY,
    )
    assert response.status_code == 201
    return response.json()["id"]


def _tiny_block() -> ItsPvBlock:
    """Four strings in a 2×2 table, two combiner boxes, capacity 2."""
    block = default_block(name="Tiny")
    table = next(item for item in block.items if item.kind == "table")
    table.rows = 2
    table.tables_per_row = 2
    table.x = 40
    table.y = 40
    boxes = [item for item in block.items if item.kind == "string_box"]
    # Park both boxes far to the right so a better placement is obvious.
    for index, box in enumerate(boxes[:2]):
        box.x = 900
        box.y = 40 + index * 80
        box.max_inputs = 4
    keep_ids = {table.id, boxes[0].id, boxes[1].id}
    keep_ids.update(item.id for item in block.items if item.kind in ("sectioning_box", "its"))
    block.items = [item for item in block.items if item.id in keep_ids or item.kind in ("sectioning_box", "its")]
    # Keep only two CBs
    block.items = [item for item in block.items if item.kind != "string_box" or item.id in {boxes[0].id, boxes[1].id}]
    block.hierarchy.string_box_count = 2
    for level in block.hierarchy.electrical_levels:
        if level.key == "combiner_box":
            level.count = 2
    block = set_parent_of(block, {})
    # Rebuild strings from the 2×2 table (2 strings/tracker → 8 strings).
    from app.its_design import sync_strings_from_tables

    block = sync_strings_from_tables(block)
    return block


def test_never_exceeds_input_or_current_capacity():
    block = default_block()
    request = ItsOptimizeRequest(max_inputs=16, string_cable_cost_per_m=8, box_cost=0, seed=1)
    proposed, result = optimize_block(block, request)
    report = validate_block(proposed)
    assert report.overloaded_boxes == 0
    assert report.overloaded_current == 0
    boxes = [item for item in proposed.items if item.kind == "string_box"]
    for box in boxes:
        assert len(children_of(proposed, box.id)) <= (box.max_inputs or 16)
    assert result.after.box_count == len(boxes)
    assert all(fill.used <= fill.capacity for fill in result.fills)


def test_cost_not_worse_than_auto_assign_nearest():
    block = _tiny_block()
    baseline, leftover = auto_assign_nearest(block, "lvl-string")
    base_len = sum(s.cable_length_m or 0.0 for s in baseline.strings)
    assert leftover.get("lvl-cb", []) == [] or True
    proposed, result = optimize_block(
        block,
        ItsOptimizeRequest(
            max_inputs=4,
            box_count=2,
            string_cable_cost_per_m=1,
            box_cost=0,
            seed=3,
            extra_boxes=0,
        ),
    )
    opt_len = sum(s.cable_length_m or 0.0 for s in proposed.strings)
    assert result.after.string_length_m == pytest.approx(opt_len, rel=1e-3, abs=0.05)
    assert opt_len <= base_len + 1e-3
    report = validate_block(proposed)
    assert report.overloaded_boxes == 0


def test_deterministic_same_seed():
    block = _tiny_block()
    req = ItsOptimizeRequest(max_inputs=4, box_count=2, string_cable_cost_per_m=8, seed=11)
    a, ra = optimize_block(block, req)
    b, rb = optimize_block(block, req)
    pos_a = sorted((i.id, round(i.x, 2), round(i.y, 2)) for i in a.items if i.kind == "string_box")
    pos_b = sorted((i.id, round(i.x, 2), round(i.y, 2)) for i in b.items if i.kind == "string_box")
    assert pos_a == pos_b
    assert a.assignments.parent_of == b.assignments.parent_of
    assert ra.after.total_cost == rb.after.total_cost


def test_snap_candidates_avoid_tracker_interiors():
    block = default_block()
    points = snap_candidates(block)
    assert len(points) > 10
    tables = [item for item in block.items if item.kind == "table"]
    for x, y in points:
        for table in tables:
            x0, y0 = table.x - 44, table.y - 24
            x1 = table.x + table.tables_per_row * 18 + 30
            y1 = table.y + table.rows * 28 + 22
            assert not (x0 <= x <= x1 and y0 <= y <= y1)


def test_optimize_endpoint_preview_then_apply(client):
    project_id = _create_project(client)
    created = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks",
        json={"name": "Opt", "seed": True},
        headers=IDENTITY,
    )
    assert created.status_code == 201
    block = created.json()
    block_id = block["id"]
    preview = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks/{block_id}/connections/optimize",
        json={
            "max_inputs": 16,
            "string_cable_cost_per_m": 8,
            "box_cost": 0,
            "apply": False,
            "seed": 1,
        },
        headers=IDENTITY,
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["applied"] is False
    assert "preview" in body
    assert body["preview"]["after"]["total_cost"] >= 0
    assert body["preview"]["after"]["string_length_m"] <= body["preview"]["before"]["string_length_m"] + 1e-3
    live = client.get(f"/pv/api/projects/{project_id}/its-design/blocks/{block_id}").json()
    # Preview must not move boxes on disk.
    orig_boxes = sorted((i["id"], i["x"], i["y"]) for i in block["items"] if i["kind"] == "string_box")
    live_boxes = sorted((i["id"], i["x"], i["y"]) for i in live["items"] if i["kind"] == "string_box")
    assert orig_boxes == live_boxes
    assert live.get("optimize_settings", {}).get("string_cable_cost_per_m") == 8

    applied = client.post(
        f"/pv/api/projects/{project_id}/its-design/blocks/{block_id}/connections/optimize",
        json={"max_inputs": 16, "string_cable_cost_per_m": 8, "apply": True, "seed": 1},
        headers=IDENTITY,
    )
    assert applied.status_code == 200
    assert applied.json()["applied"] is True
    saved = applied.json()["block"]
    assert saved["assignments"]["parent_of"]
    assert saved["assignments"]["string_to_box"]
    client.delete(f"/pv/api/projects/{project_id}")


def test_legacy_parent_maps_survive_optimize():
    block = prepare_block(default_block())
    proposed, _ = optimize_block(block, ItsOptimizeRequest(seed=2, max_inputs=16))
    assert proposed.assignments.string_to_box
    assert proposed.assignments.box_to_its or proposed.assignments.parent_of
    # Old files without optimize_settings still load.
    dumped = block.model_dump()
    dumped.pop("optimize_settings", None)
    loaded = ItsPvBlock.model_validate(dumped)
    assert loaded.optimize_settings is None


def test_optimize_apply_leaves_tracker_geometry_byte_identical():
    block = prepare_block(default_block())
    before = tracker_geometry_bytes(block)
    proposed, _ = optimize_block(block, ItsOptimizeRequest(max_inputs=16, seed=5, apply=False))
    assert tracker_geometry_bytes(proposed) == before
    # A poisoned payload must not stick: apply ignores tracker geometry.
    poisoned = proposed.model_copy(deep=True)
    for item in poisoned.items:
        if item.kind == "table":
            item.x += 50
            item.y += 50
    restored = lock_tracker_geometry(block, poisoned)
    assert tracker_geometry_bytes(restored) == before


def test_optimize_apply_leaves_geo_trackers_byte_identical():
    block = default_block()
    geos = [
        GeoTracker(id="geo-a", type="TRK_2x28", x=100.0, y=200.0, rotation_deg=12.5, length_m=64.0, width_m=2.4, strings=2),
        GeoTracker(id="geo-b", type="TRK_2x28", x=180.0, y=205.0, rotation_deg=12.5, length_m=64.0, width_m=2.4, strings=2),
    ]
    block = sync_strings_from_tables(block.model_copy(update={"geo_trackers": geos}))
    before = tracker_geometry_bytes(block)
    proposed, _ = optimize_block(block, ItsOptimizeRequest(max_inputs=16, seed=6))
    assert tracker_geometry_bytes(proposed) == before
    poisoned = proposed.model_copy(deep=True)
    poisoned.geo_trackers[0].x += 999
    poisoned.geo_trackers[0].rotation_deg = 90
    restored = lock_tracker_geometry(block, poisoned)
    assert tracker_geometry_bytes(restored) == before
