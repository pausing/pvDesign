from app.its_snap import nudge_delta, snap_point, snap_to_assets, snap_to_grid, world_to_grid, grid_to_world


def test_snap_to_grid_axes():
    x, y = snap_to_grid(1.4, 2.6, step_x=1, step_y=0.5)
    assert (x, y) == (1.0, 2.5)


def test_snap_disabled_passthrough():
    assert snap_to_grid(1.4, 2.6, enabled=False) == (1.4, 2.6)


def test_rotated_grid_roundtrip():
    ox, oy, ang = 10.0, 20.0, 30.0
    gx, gy = world_to_grid(15, 25, ox, oy, ang)
    x, y = grid_to_world(gx, gy, ox, oy, ang)
    assert abs(x - 15) < 1e-9
    assert abs(y - 25) < 1e-9
    sx, sy = snap_to_grid(15.2, 24.7, step_x=1, step_y=1, origin_x=ox, origin_y=oy, rotation_deg=ang)
    gx2, gy2 = world_to_grid(sx, sy, ox, oy, ang)
    assert abs(gx2 - round(gx2)) < 1e-9
    assert abs(gy2 - round(gy2)) < 1e-9


def test_snap_to_asset_centre_and_edge():
    others = [(0.0, 0.0, 10.0, 4.0, 0.0)]
    cx, cy = snap_to_assets(0.2, 0.1, others, threshold=1.0)
    assert (cx, cy) == (0.0, 0.0)
    ex, ey = snap_to_assets(5.1, 0.05, others, threshold=1.0)
    assert abs(ex - 5.0) < 1e-9
    assert abs(ey) < 1e-9


def test_snap_point_magnet_then_asset():
    settings = {
        "magnet": True,
        "step_x": 1,
        "step_y": 1,
        "origin_x": 0,
        "origin_y": 0,
        "rotation_deg": 0,
        "snap_to_asset": True,
    }
    x, y = snap_point(0.4, 0.4, settings, others=[(0.0, 0.0, 2.0, 2.0, 0.0)])
    assert (x, y) == (0.0, 0.0)


def test_nudge_shift_is_ten_steps():
    d1 = nudge_delta(1, 0, {"step_x": 2, "step_y": 3, "origin_x": 0, "origin_y": 0, "rotation_deg": 0})
    d10 = nudge_delta(1, 0, {"step_x": 2, "step_y": 3, "origin_x": 0, "origin_y": 0, "rotation_deg": 0}, shift=True)
    assert d1 == (2.0, 0.0)
    assert d10 == (20.0, 0.0)
