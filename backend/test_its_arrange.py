from app.its_arrange import (
    ArrangeGeom,
    align_poses,
    distribute_poses,
    grid_nm,
    match_rotation,
    mirror_poses,
    row_ew,
    stack_ns,
)
from app.its_snap import snap_to_grid
from app.models import ItsPlacementSettings


def _g(i, x, y, length=64.0, width=2.4):
    return ArrangeGeom(id=i, cx=x, cy=y, length=length, width=width, rotation=12.0)


def test_stack_ns_south_canvas_y_down():
    items = [_g("a", 0, 0), _g("b", 8, 3), _g("c", -2, 1)]
    poses = {p.id: p for p in stack_ns(items, ["a", "b", "c"], gap=0.5, direction="south", y_up=False)}
    assert poses["a"].x == 0 and poses["a"].y == 0
    assert poses["a"].rotation == 0
    # 64/2 + 64/2 + 0.5 = 64.5
    assert poses["b"].x == 0
    assert poses["b"].y == 64.5
    assert poses["c"].y == 129.0


def test_stack_ns_north_geo_y_up():
    items = [_g("a", 0, 10), _g("b", 1, 0)]
    poses = {p.id: p for p in stack_ns(items, ["a", "b"], gap=1, direction="south", y_up=True)}
    assert poses["a"].y == 10
    assert poses["b"].y == 10 - 65  # south decreases Y


def test_row_ew_east_pitch():
    items = [_g("a", 0, 0, width=2.4), _g("b", 9, 4), _g("c", 1, 1)]
    poses = {p.id: p for p in row_ew(items, ["a", "b", "c"], pitch=3.0, direction="east")}
    assert poses["a"].x == 0
    assert poses["b"].x == 3
    assert poses["c"].x == 6
    assert poses["b"].y == 0


def test_grid_2x2():
    items = [_g("a", 0, 0), _g("b", 1, 1), _g("c", 2, 2), _g("d", 3, 3)]
    poses = {p.id: p for p in grid_nm(items, ["a", "b", "c", "d"], columns=2, pitch_x=5, gap_y=1, y_up=False)}
    assert poses["a"].x == 0 and poses["a"].y == 0
    assert poses["b"].x == 5 and poses["b"].y == 0
    assert poses["c"].x == 0 and poses["c"].y == 65
    assert poses["d"].x == 5 and poses["d"].y == 65


def test_align_and_distribute():
    items = [_g("a", 0, 0), _g("b", 10, 4), _g("c", 4, 8)]
    aligned = {p.id: p for p in align_poses(items, "left", y_up=False)}
    assert aligned["a"].x == aligned["b"].x == aligned["c"].x == 0
    dist = {p.id: p for p in distribute_poses(items, "x", ["a", "b", "c"])}
    assert dist["a"].x == 0
    assert dist["b"].x == 10
    assert dist["c"].x == 5


def test_match_rotation_and_mirror():
    items = [_g("a", 0, 0), _g("b", 4, 0)]
    items[0] = ArrangeGeom("a", 0, 0, 64, 2.4, 15)
    items[1] = ArrangeGeom("b", 4, 0, 64, 2.4, 40)
    matched = {p.id: p for p in match_rotation(items, ["a", "b"])}
    assert matched["b"].rotation == 15
    mir = {p.id: p for p in mirror_poses(items, "x", ["a"])}
    assert mir["b"].x == -4
    assert mir["a"].x == 0


def test_stack_respects_magnet():
    items = [_g("a", 0.2, 0.2, length=2), _g("b", 1, 1, length=2)]
    settings = ItsPlacementSettings(magnet=True, step_x=1, step_y=1, snap_to_asset=False)
    poses = stack_ns(items, ["a", "b"], gap=0, settings=settings, y_up=False)
    sx, sy = snap_to_grid(poses[0].x, poses[0].y, step_x=1, step_y=1)
    assert (poses[0].x, poses[0].y) == (sx, sy)
