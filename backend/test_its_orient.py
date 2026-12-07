import pytest

from app.its_design import default_block, prepare_block, sync_strings_from_tables, tracker_ends_for_string
from app.its_orient import acad_to_north_cw, axis_unit, ensure_north_cw_convention, ns_deviation_deg, set_trackers_ns
from app.models import GeoTracker


def test_acad_zero_east_becomes_ninety_ew():
    assert acad_to_north_cw(0) == 90
    assert ns_deviation_deg(0) == 0
    assert ns_deviation_deg(90) == 90
    assert ns_deviation_deg(5) == 5
    assert ns_deviation_deg(175) == 5


def test_axis_unit_rot0_is_north():
    dx, dy = axis_unit(0, y_up=True)
    assert abs(dx) < 1e-9 and dy == 1
    dx, dy = axis_unit(0, y_up=False)
    assert abs(dx) < 1e-9 and dy == -1
    dx, dy = axis_unit(90, y_up=True)
    assert dx == 1 and abs(dy) < 1e-9


def test_legacy_geo_rot0_stays_ew_after_prepare():
    block = default_block()
    block.rotation_north_cw = False
    block.items = [i for i in block.items if i.kind != "table"]
    block.geo_trackers = [
        GeoTracker(id="geo-1", type="TRK", x=0, y=0, rotation_deg=0, length_m=64, width_m=2.4, strings=2),
    ]
    block = prepare_block(sync_strings_from_tables(block))
    assert block.rotation_north_cw is True
    assert block.geo_trackers[0].rotation_deg == 90
    again = ensure_north_cw_convention(block)
    assert again.geo_trackers[0].rotation_deg == 90
    left, right = tracker_ends_for_string(block, block.strings[0])
    assert left[0] == pytest.approx(-32)
    assert right[0] == pytest.approx(32)


def test_grid_default_ends_are_ns():
    block = prepare_block(default_block())
    string = block.strings[0]
    a, b = tracker_ends_for_string(block, string)
    # N-S: same X, different Y
    assert abs(a[0] - b[0]) < 1e-6
    assert abs(a[1] - b[1]) == 22


def test_set_trackers_ns_rotation_only():
    block = default_block()
    block.rotation_north_cw = True
    block.items = [i for i in block.items if i.kind != "table"]
    block.geo_trackers = [
        GeoTracker(id="geo-1", type="TRK", x=10, y=20, rotation_deg=37, length_m=64, width_m=2.4, strings=2),
    ]
    block = prepare_block(sync_strings_from_tables(block))
    moved = set_trackers_ns(block, ["geo-1"])
    assert moved.geo_trackers[0].rotation_deg == 0
    assert moved.geo_trackers[0].x == 10
    assert moved.geo_trackers[0].y == 20
