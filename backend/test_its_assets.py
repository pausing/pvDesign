"""Plant asset inventory: properties, Excel roundtrip, parent_of, geometry lock."""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from io import BytesIO

os.environ["PVDES_DATA_DIR"] = "/tmp/pvdes_assets_test_data"
os.environ["PV_BASE_PATH"] = "/pv"

from app.its_design import parent_of_map, tracker_geometry_bytes  # noqa: E402
from app.main import app  # noqa: E402

IDENTITY = {
    "X-Powerlearn-User-Id": "user-42",
    "X-Powerlearn-Email": "pablo@powerlearn.us",
    "X-Powerlearn-Admin": "true",
}


@pytest.fixture
def client():
    return TestClient(app)


def _create(client: TestClient) -> tuple[str, str]:
    response = client.post(
        "/pv/api/projects",
        json={"name": "Asset Plant", "site": "Lab", "seed_catalog": True, "module": "its_design"},
        headers=IDENTITY,
    )
    assert response.status_code == 201
    project = response.json()
    block_id = project["its_design"]["blocks"][0]["id"]
    return project["id"], block_id


def _project(client: TestClient, project_id: str) -> dict:
    return client.get(f"/pv/api/projects/{project_id}").json()


def test_list_assets_includes_trackers_and_boxes(client):
    project_id, _ = _create(client)
    body = client.get(f"/pv/api/projects/{project_id}/assets").json()
    types = {row["type"] for row in body["assets"]}
    assert "tracker" in types
    assert "string_box" in types
    assert "its" in types
    assert body["count"] == len(body["assets"])
    client.delete(f"/pv/api/projects/{project_id}")


def test_export_import_roundtrip_identity(client):
    project_id, _ = _create(client)
    before = _project(client, project_id)
    before_rows = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    geo_before = {
        b["id"]: tracker_geometry_bytes(__import__("app.models", fromlist=["ItsPvBlock"]).ItsPvBlock.model_validate(b))
        for b in before["its_design"]["blocks"]
    }
    xlsx = client.get(f"/pv/api/projects/{project_id}/assets/export").content
    preview = client.post(
        f"/pv/api/projects/{project_id}/assets/parse",
        files={"file": ("assets.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert preview["errors"] == []
    assert preview["moved"] == []
    assert preview["changed"] == []
    assert preview["new"] == []
    applied = client.post(
        f"/pv/api/projects/{project_id}/assets/import?create_new=false&delete_missing=false",
        files={"file": ("assets.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert applied["applied"] is True
    after = _project(client, project_id)
    after_rows = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    assert [(r["id"], r["parent_id"], r["x_local"], r["y_local"]) for r in after_rows] == [
        (r["id"], r["parent_id"], r["x_local"], r["y_local"]) for r in before_rows
    ]
    from app.models import ItsPvBlock

    for block in after["its_design"]["blocks"]:
        assert tracker_geometry_bytes(ItsPvBlock.model_validate(block)) == geo_before[block["id"]]
    client.delete(f"/pv/api/projects/{project_id}")


def test_patch_moves_box_and_updates_cable_length(client):
    project_id, _ = _create(client)
    assets = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    box = next(r for r in assets if r["type"] == "string_box")
    project = _project(client, project_id)
    block = project["its_design"]["blocks"][0]
    strings = [s for s in block["strings"] if block["assignments"]["parent_of"].get(s["id"]) == box["id"]]
    assert strings
    before_len = strings[0]["cable_length_m"]
    patched = client.patch(
        f"/pv/api/projects/{project_id}/assets/{box['id']}",
        json={"x": box["x_local"] + 40, "y": box["y_local"] + 10, "coord_space": "local"},
    ).json()
    after_block = patched["project"]["its_design"]["blocks"][0]
    after_s = next(s for s in after_block["strings"] if s["id"] == strings[0]["id"])
    assert after_s["cable_length_m"] != before_len
    client.delete(f"/pv/api/projects/{project_id}")


def test_validation_errors_duplicate_and_bad_coords(client):
    project_id, _ = _create(client)
    xlsx = client.get(f"/pv/api/projects/{project_id}/assets/export").content
    wb = load_workbook(BytesIO(xlsx))
    ws = wb["Assets"]
    ws["A2"] = ws["A3"].value
    ws["F4"] = "not-a-number"
    buf = BytesIO()
    wb.save(buf)
    preview = client.post(
        f"/pv/api/projects/{project_id}/assets/parse",
        files={"file": ("bad.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert any("duplicate" in e.lower() for e in preview["errors"])
    assert any("not numeric" in e.lower() for e in preview["errors"])
    applied = client.post(
        f"/pv/api/projects/{project_id}/assets/import",
        files={"file": ("bad.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert applied["applied"] is False
    client.delete(f"/pv/api/projects/{project_id}")


def test_unknown_parent_is_error(client):
    project_id, _ = _create(client)
    xlsx = client.get(f"/pv/api/projects/{project_id}/assets/export").content
    wb = load_workbook(BytesIO(xlsx))
    ws = wb["Assets"]
    ws["M2"] = "does-not-exist"
    buf = BytesIO()
    wb.save(buf)
    preview = client.post(
        f"/pv/api/projects/{project_id}/assets/parse",
        files={"file": ("bad.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert any("unknown parent" in e.lower() for e in preview["errors"])
    client.delete(f"/pv/api/projects/{project_id}")


def test_create_new_asset_from_xlsx(client):
    project_id, _ = _create(client)
    before = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    xlsx = client.get(f"/pv/api/projects/{project_id}/assets/export").content
    wb = load_workbook(BytesIO(xlsx))
    ws = wb["Assets"]
    r = ws.max_row + 1
    ws.cell(r, 1, "cb-extra-1")
    ws.cell(r, 2, "string_box")
    ws.cell(r, 3, "Extra CB")
    ws.cell(r, 6, 10)
    ws.cell(r, 7, 20)
    buf = BytesIO()
    wb.save(buf)
    applied = client.post(
        f"/pv/api/projects/{project_id}/assets/import?create_new=true",
        files={"file": ("new.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert applied["applied"] is True
    after = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    assert len(after) == len(before) + 1
    extra = next(a for a in after if a["id"] == "cb-extra-1")
    assert extra["name"] == "Extra CB"
    client.delete(f"/pv/api/projects/{project_id}")


def test_parent_change_updates_parent_of(client):
    project_id, _ = _create(client)
    assets = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    trackers = [a for a in assets if a["type"] == "tracker"]
    boxes = [a for a in assets if a["type"] == "string_box"]
    tracker = next(t for t in trackers if t["parent_id"])
    other = next(b for b in boxes if b["id"] != tracker["parent_id"])
    client.patch(
        f"/pv/api/projects/{project_id}/assets/{tracker['id']}",
        json={"parent_id": other["id"]},
    )
    project = _project(client, project_id)
    block = project["its_design"]["blocks"][0]
    from app.models import ItsPvBlock

    mapped = parent_of_map(ItsPvBlock.model_validate(block))
    unit_strings = [s["id"] for s in block["strings"] if s["id"] in mapped and mapped[s["id"]] == other["id"]]
    assert unit_strings
    assert other["id"] in mapped.values()
    assert block["assignments"]["string_to_box"]
    client.delete(f"/pv/api/projects/{project_id}")


def test_box_only_xlsx_edit_does_not_move_trackers(client):
    project_id, _ = _create(client)
    from app.models import ItsPvBlock

    before = ItsPvBlock.model_validate(_project(client, project_id)["its_design"]["blocks"][0])
    dump = tracker_geometry_bytes(before)
    xlsx = client.get(f"/pv/api/projects/{project_id}/assets/export").content
    wb = load_workbook(BytesIO(xlsx))
    ws = wb["Assets"]
    # Column B is Type
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, 2).value == "string_box":
            ws.cell(r, 6, (ws.cell(r, 6).value or 0) + 15)
            break
    buf = BytesIO()
    wb.save(buf)
    applied = client.post(
        f"/pv/api/projects/{project_id}/assets/import?create_new=false",
        files={"file": ("boxes.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert applied["applied"] is True
    after = ItsPvBlock.model_validate(_project(client, project_id)["its_design"]["blocks"][0])
    assert tracker_geometry_bytes(after) == dump
    client.delete(f"/pv/api/projects/{project_id}")


def test_offset_and_crs_toggle(client):
    project_id, _ = _create(client)
    client.patch(f"/pv/api/projects/{project_id}", json={"crs": {"epsg": 32630, "origin_x": 500000, "origin_y": 4100000}})
    assets = client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"]
    box = next(a for a in assets if a["type"] == "its")
    client.post(
        f"/pv/api/projects/{project_id}/assets/offset",
        json={"ids": [box["id"]], "dx": 5, "dy": -3, "coord_space": "crs"},
    )
    after = next(a for a in client.get(f"/pv/api/projects/{project_id}/assets").json()["assets"] if a["id"] == box["id"])
    assert after["x_local"] == pytest.approx(box["x_local"] + 5, abs=0.02)
    assert after["y_local"] == pytest.approx(box["y_local"] - 3, abs=0.02)
    assert after["x_crs"] == pytest.approx(500000 + after["x_local"], abs=0.02)
    client.delete(f"/pv/api/projects/{project_id}")


def test_geo_tracker_patch_and_workbook(client):
    project_id, block_id = _create(client)
    project = _project(client, project_id)
    block = project["its_design"]["blocks"][0]
    geo = {
        "id": "geo-t1",
        "type": "TRK_2x28",
        "x": 10.0,
        "y": 20.0,
        "rotation_deg": 15.0,
        "length_m": 64.0,
        "width_m": 2.4,
        "strings": 2,
        "pv_block_id": block_id,
    }
    block["geo_trackers"] = [geo]
    block["items"] = [i for i in block["items"] if i["kind"] != "table"]
    block["strings"] = [
        {"id": "geo-t1-s001", "name": "T1 S1", "table_id": "geo-t1", "spec_id": None},
        {"id": "geo-t1-s002", "name": "T1 S2", "table_id": "geo-t1", "spec_id": None},
    ]
    boxes = [i for i in block["items"] if i["kind"] == "string_box"]
    block["assignments"] = {"parent_of": {"geo-t1-s001": boxes[0]["id"], "geo-t1-s002": boxes[0]["id"]}, "string_to_box": {}, "box_to_its": {}}
    client.patch(f"/pv/api/projects/{project_id}", json={"its_design": {"blocks": [block]}, "crs": {"epsg": 25830, "origin_x": 1000, "origin_y": 2000}})
    patched = client.patch(
        f"/pv/api/projects/{project_id}/assets/geo-t1",
        json={"x": 1012, "y": 2024, "coord_space": "crs", "rotation_deg": 30, "name": "Moved"},
    ).json()
    gt = patched["project"]["its_design"]["blocks"][0]["geo_trackers"][0]
    assert gt["x"] == pytest.approx(12, abs=0.001)
    assert gt["y"] == pytest.approx(24, abs=0.001)
    assert gt["rotation_deg"] == 30
    assert gt["type"] == "Moved"
    xlsx = client.get(f"/pv/api/projects/{project_id}/assets/export").content
    wb = load_workbook(BytesIO(xlsx))
    assert wb["Info"]["B5"].value == 25830 or "EPSG" in str(wb["Info"]["A5"].value)
    client.delete(f"/pv/api/projects/{project_id}")
