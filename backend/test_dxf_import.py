"""DXF inspect / preview / apply using a synthetic ezdxf fixture."""

from __future__ import annotations

import os
from pathlib import Path

import ezdxf
import pytest
from fastapi.testclient import TestClient

os.environ["PVDES_DATA_DIR"] = "/tmp/pvdes_dxf_test_data"
os.environ["PV_BASE_PATH"] = "/pv"
os.environ["PVDES_DXF_DIR"] = "/tmp/pvdes_dxf_sessions"

from app.dxf_import import build_preview, inspect_doc, strings_from_type_name  # noqa: E402
from app.geo import geo_axis_ends, has_geo  # noqa: E402
from app.its_design import prepare_block, tracker_ends_for_string  # noqa: E402
from app.its_optimize import optimize_block, snap_candidates  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DxfLayerMapping, DxfPreviewRequest, GeoTracker, ItsOptimizeRequest  # noqa: E402

IDENTITY = {
    "X-Powerlearn-User-Id": "user-42",
    "X-Powerlearn-Email": "pablo@powerlearn.us",
    "X-Powerlearn-Admin": "true",
}


@pytest.fixture
def client():
    return TestClient(app)


def _add_tracker_block(doc, name: str, length: float = 64.0, width: float = 2.4) -> None:
    blk = doc.blocks.new(name)
    hl, hw = length / 2.0, width / 2.0
    blk.add_lwpolyline([(-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw)], close=True)
    blk.add_attdef(tag="STRINGS", text="2", insert=(0, 0))
    blk.add_attdef(tag="TRACKER_ID", text="", insert=(0, 1))


def make_fixture(*, mm: bool = False, xref: bool = True) -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4 if mm else 6
    scale = 1000.0 if mm else 1.0
    for layer in ("PV_TRACKERS", "PV_BLOCKS", "PV_CB", "PV_ITS", "HATCHES"):
        if layer not in doc.layers:
            doc.layers.add(layer)
    _add_tracker_block(doc, "TRK_2x28", 64.0 * (1 if not mm else 1), 2.4)
    # Nested block used as tracker type
    inner = doc.blocks.new("TRK_NEST_INNER")
    inner.add_lwpolyline([(-30, -1.1), (30, -1.1), (30, 1.1), (-30, 1.1)], close=True)
    outer = doc.blocks.new("TRK_2x32")
    outer.add_blockref("TRK_NEST_INNER", (0, 0))
    outer.add_attdef(tag="STRINGS", text="2", insert=(0, 0))

    msp = doc.modelspace()
    ins = msp.add_blockref(
        "TRK_2x28",
        (100 * scale, 200 * scale),
        dxfattribs={"layer": "PV_TRACKERS", "rotation": 15},
    )
    ins.add_auto_attribs({"STRINGS": "2", "TRACKER_ID": "T-A"})
    ins2 = msp.add_blockref(
        "TRK_2x32",
        (180 * scale, 200 * scale),
        dxfattribs={"layer": "PV_TRACKERS", "rotation": 15},
    )
    ins2.add_auto_attribs({"STRINGS": "2", "TRACKER_ID": "T-B"})

    # Closed rectangular polyline tracker, unrotated
    msp.add_lwpolyline(
        [
            (90 * scale, 250 * scale),
            (154 * scale, 250 * scale),
            (154 * scale, 252.4 * scale),
            (90 * scale, 252.4 * scale),
        ],
        close=True,
        dxfattribs={"layer": "PV_TRACKERS"},
    )

    # PV block boundary + label
    msp.add_lwpolyline(
        [
            (50 * scale, 150 * scale),
            (250 * scale, 150 * scale),
            (250 * scale, 280 * scale),
            (50 * scale, 280 * scale),
        ],
        close=True,
        dxfattribs={"layer": "PV_BLOCKS"},
    )
    msp.add_text("BLK-01", dxfattribs={"layer": "PV_BLOCKS", "height": 2 * scale}).set_placement(
        (120 * scale, 160 * scale)
    )

    cb = doc.blocks.new("CB_BOX")
    cb.add_lwpolyline([(-1, -1), (1, -1), (1, 1), (-1, 1)], close=True)
    msp.add_blockref("CB_BOX", (140 * scale, 230 * scale), dxfattribs={"layer": "PV_CB"})
    its = doc.blocks.new("ITS_SKID")
    its.add_lwpolyline([(-4, -3), (4, -3), (4, 3), (-4, 3)], close=True)
    msp.add_blockref("ITS_SKID", (220 * scale, 170 * scale), dxfattribs={"layer": "PV_ITS"})

    hatch = msp.add_hatch(color=1, dxfattribs={"layer": "HATCHES"})
    hatch.paths.add_polyline_path([(0, 0), (10 * scale, 0), (10 * scale, 10 * scale)], is_closed=True)

    if xref:
        xref_blk = doc.blocks.new("SITE_XREF")
        xref_blk.block.dxf.flags = 4
        msp.add_blockref("SITE_XREF", (0, 0), dxfattribs={"layer": "0"})

    path = Path("/tmp/pvdes_dxf_sessions")
    path.mkdir(parents=True, exist_ok=True)
    out = path / "fixture.dxf"
    doc.saveas(str(out))
    return out.read_bytes()


def test_type_name_strings_guess():
    assert strings_from_type_name("TRK_2x28") == 2
    assert strings_from_type_name("trk-3x52") == 3
    assert strings_from_type_name("OTHER") is None


def test_inspect_fixture_warnings():
    data = make_fixture()
    path = Path("/tmp/pvdes_dxf_sessions")
    path.mkdir(parents=True, exist_ok=True)
    f = path / "fix.dxf"
    f.write_bytes(data)
    doc = ezdxf.readfile(str(f))
    info = inspect_doc(doc, "fix.dxf")
    names = {b["name"] for b in info["block_names"]}
    assert "TRK_2x28" in names
    assert info["insunits"] == 6
    joined = " ".join(info["warnings"]).lower()
    assert "xref" in joined
    assert "hatch" in joined
    assert info["bbox"] is not None


def test_mm_units_converted_to_metres():
    data = make_fixture(mm=True, xref=False)
    tmp = Path("/tmp/pvdes_dxf_sessions/mm.dxf")
    tmp.write_bytes(data)
    doc = ezdxf.readfile(str(tmp))
    req = DxfPreviewRequest(token="x", epsg=32630, mapping=DxfLayerMapping())
    preview = build_preview(doc, req, "mm.dxf")
    assert preview["insunits"] == 4
    assert preview["unit_scale"] == 0.001
    assert preview["tracker_count"] >= 3
    xs = [t["x"] for t in preview["trackers"]]
    # Insertion was 100000 mm → 100 m
    assert min(xs) == pytest.approx(90, abs=2) or any(abs(x - 100) < 2 for x in xs)


def test_preview_counts_and_rotation():
    raw = make_fixture(xref=False)
    tmp = Path("/tmp/pvdes_dxf_sessions/prev.dxf")
    tmp.write_bytes(raw)
    doc = ezdxf.readfile(str(tmp))
    req = DxfPreviewRequest(token="x", epsg=25830)
    preview = build_preview(doc, req, "a.dxf")
    assert preview["tracker_count"] == 3
    assert preview["strings_total"] == 2 + 2 + 2
    assert preview["pv_block_count"] == 1
    assert preview["cb_count"] == 1
    assert preview["its_count"] == 1
    rotated = next(t for t in preview["trackers"] if t["type"] == "TRK_2x28")
    assert rotated["rotation_deg"] == pytest.approx(75, abs=0.2)
    assert rotated["strings"] == 2
    assert all(t.get("pv_block_name") == "BLK-01" for t in preview["trackers"])


def test_geo_cable_length_manhattan_metres():
    from app.its_design import default_block, set_parent_of
    from app.models import ItsPlacedItem

    block = default_block()
    block.items = [i for i in block.items if i.kind != "table"]
    block.rotation_north_cw = True
    block.geo_trackers = [
        GeoTracker(id="geo-1", type="TRK_2x28", x=0, y=0, rotation_deg=0, length_m=64, width_m=2.4, strings=2),
    ]
    block.items.append(
        ItsPlacedItem(id="sb-geo", name="CB", kind="string_box", spec_id="its-sb-16", x=40, y=10, level_id="lvl-cb")
    )
    block = prepare_block(block)
    from app.its_design import sync_strings_from_tables

    block = sync_strings_from_tables(block)
    sid = block.strings[0].id
    block = set_parent_of(block, {sid: "sb-geo"})
    string = next(s for s in block.strings if s.id == sid)
    left, right = tracker_ends_for_string(block, string)
    # Rotation 0 = N-S: module ends at y = ±32.
    assert left[0] == pytest.approx(0)
    assert right[0] == pytest.approx(0)
    ys = sorted([left[1], right[1]])
    assert ys[0] == pytest.approx(-32)
    assert ys[1] == pytest.approx(32)
    # Closest end is (0, 32), box at (40, 10): Manhattan 40 + 22 = 62
    assert string.cable_length_m == pytest.approx(62.0, abs=0.05)
    assert string.cable_length_euclid_m is not None
    assert string.cable_length_euclid_m < string.cable_length_m + 1e-6


def test_geo_optimize_snaps_off_footprints():
    from app.its_design import default_block, sync_strings_from_tables

    block = default_block()
    block.items = [i for i in block.items if i.kind != "table"]
    block.geo_trackers = [
        GeoTracker(id=f"geo-{i}", type="TRK", x=float(i * 10), y=0, rotation_deg=0, length_m=8, width_m=2, strings=2)
        for i in range(4)
    ]
    block = sync_strings_from_tables(block)
    points = snap_candidates(block)
    assert len(points) > 5
    for x, y in points:
        for t in block.geo_trackers:
            from app.geo import point_in_obb

            assert not point_in_obb(x, y, t, pad=0.2)
    proposed, result = optimize_block(
        block,
        ItsOptimizeRequest(max_inputs=4, box_count=2, string_cable_cost_per_m=1, box_cost=0, seed=2),
    )
    assert has_geo(proposed)
    assert result.after.string_length_m >= 0
    assert result.snap_rule.startswith("Georeferenced")


def _create_project(client: TestClient) -> str:
    response = client.post(
        "/pv/api/projects",
        json={"name": "DXF Plant", "site": "Lab", "seed_catalog": False, "module": "layout_config"},
        headers=IDENTITY,
    )
    assert response.status_code == 201
    pid = response.json()["id"]
    created = client.post(
        f"/pv/api/projects/{pid}/its-design/blocks",
        json={"name": "PV block 1", "seed": True},
        headers=IDENTITY,
    )
    assert created.status_code == 201
    return pid


def test_dxf_endpoints_inspect_preview_apply(client: TestClient):
    pid = _create_project(client)
    data = make_fixture(xref=True)
    inspect = client.post(
        f"/pv/api/projects/{pid}/dxf/inspect",
        files={"file": ("plant.dxf", data, "application/dxf")},
        headers=IDENTITY,
    )
    assert inspect.status_code == 200, inspect.text
    body = inspect.json()
    assert body["token"]
    assert any(w.lower().find("xref") >= 0 for w in body["warnings"])
    token = body["token"]
    preview = client.post(
        f"/pv/api/projects/{pid}/dxf/preview",
        json={"token": token, "epsg": 32630, "current_block_only": True, "import_boxes": True},
        headers=IDENTITY,
    )
    assert preview.status_code == 200, preview.text
    pv = preview.json()["preview"]
    assert pv["tracker_count"] >= 3
    apply = client.post(
        f"/pv/api/projects/{pid}/dxf/apply",
        json={"token": token, "epsg": 32630, "current_block_only": True, "import_boxes": True},
        headers=IDENTITY,
    )
    assert apply.status_code == 200, apply.text
    project = apply.json()["project"]
    assert project["crs"]["epsg"] == 32630
    block = project["its_design"]["blocks"][0]
    assert len(block["geo_trackers"]) >= 3
    assert block["strings"]
    ends = geo_axis_ends(GeoTracker.model_validate(block["geo_trackers"][0]))
    assert ends[0] != ends[1]


def test_dwg_rejected(client: TestClient):
    pid = _create_project(client)
    res = client.post(
        f"/pv/api/projects/{pid}/dxf/inspect",
        files={"file": ("plant.dwg", b"AC1027junk", "application/octet-stream")},
        headers=IDENTITY,
    )
    assert res.status_code == 400
    assert "DXF" in res.json()["detail"]


def test_legacy_grid_plant_untouched():
    from app.its_design import default_block

    block = default_block()
    assert not has_geo(block)
    dumped = block.model_dump()
    assert dumped.get("geo_trackers") == []
    from app.models import ItsPvBlock

    loaded = ItsPvBlock.model_validate({k: v for k, v in dumped.items() if k != "geo_trackers"})
    assert loaded.geo_trackers == []
