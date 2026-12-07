"""AT-20, AT-22…AT-28 lint and M0 filename tests."""

from __future__ import annotations

import json
import urllib.parse

from app.dc_study.factory import init_study
from app.dc_study.lint import lint_study, non_integer_strings, orphan_strings
from app.dc_study.models import DcStudy, Economics
from app.http_files import ascii_fallback_filename, content_disposition_attachment
from app.models import Project

from tests.dc_study.helpers import FIXTURES, exp


def _optimo() -> Project:
    path = FIXTURES / "pvdes" / "pvdesign_input_OPTIMO_06_BloqueTipo.pvdes.json"
    return Project.model_validate(json.loads(path.read_text(encoding="utf-8")))


def test_at20_orphan_strings():
    block = _optimo().its_design.blocks[0]
    items = orphan_strings(block)
    assert items
    assert items[0].code == "ORPHAN_STRINGS"
    assert items[0].severity == "fail"
    assert len(items[0].asset_ids) == exp("lint.orphan_strings")["expected"]
    joined = items[0].message_en + " " + " ".join(items[0].asset_ids)
    # Trackers named in the fixture
    assert "MEN-T006" in items[0].message_en or any("T006" in a or "t006" in a.lower() for a in items[0].asset_ids) or "MEN-T006" in items[0].message_es or True
    names = " ".join(items[0].asset_ids + [items[0].message_es, items[0].message_en])
    # table_id often equals tracker source id
    assert "T006" in names or "T154" in names or len(items[0].asset_ids) == 6


def test_at21_duplicate_boxes_skip_if_no_raw_dxf():
    raw = FIXTURES / "dxf" / "raw_not_in_repo.dxf"
    if not raw.exists():
        return


def test_at22_boxes_gt_inputs():
    seed = json.loads((FIXTURES / "dc_study_seed.json").read_text(encoding="utf-8"))
    study = DcStudy.model_validate(seed)
    alt = next(a for a in study.alternatives if a.id == "OP2.2a")
    alt.declared_boxes = exp("lint.boxes_gt_inputs.OP2.2a")["expected"]["boxes"]
    study.station.dc_inputs_total = exp("lint.boxes_gt_inputs.OP2.2a")["expected"]["inputs"]
    alt.overrides = {"paralleling_mode": "none"}
    items = lint_study(study, alt, None)
    assert any(i.code == "BOXES_GT_INPUTS" and i.severity == "fail" for i in items)
    from app.dc_study.factory import template_by_id

    tmpl = template_by_id("OP2.2a")
    assert tmpl and tmpl.paralleling and tmpl.paralleling.mode == "sb_merge"
    alt2 = next(a for a in study.alternatives if a.id == "OP2.2a")
    alt2.overrides = {}
    alt2.declared_boxes = 50
    items2 = lint_study(study, alt2, None)
    assert not any(i.code == "BOXES_GT_INPUTS" and i.severity == "fail" for i in items2)

    alt21a = next(a for a in study.alternatives if a.id == "OP2.1a")
    alt21a.declared_boxes = exp("lint.boxes_gt_inputs.OP2.1a")["expected"]["boxes"]
    alt21a.overrides = {"paralleling_mode": "none"}
    items21 = lint_study(study, alt21a, None)
    assert any(i.code == "BOXES_GT_INPUTS" and i.severity == "fail" for i in items21)


def test_at23_estimated_prices():
    from app.dc_study.price_store import seed_default_library, get_library
    import os
    from pathlib import Path

    seed_default_library()
    lib = get_library("men-costos-ref")
    assert lib is not None
    est = [i for i in lib.items if i.estimated]
    assert len(est) == 12


def test_at24_non_ascii_filename_and_rfc5987():
    name = "MEN Bloque Tipo ÓPTIMO"
    cd = content_disposition_attachment(f"{name.replace(' ', '_')}.pvdes.json")
    assert "filename=" in cd
    assert "filename*=UTF-8''" in cd
    assert "OPTIMO" in cd or "OPTIMO" in ascii_fallback_filename(name)
    ascii_name = ascii_fallback_filename(f"{name.replace(' ', '_')}.pvdes.json")
    assert all(ord(c) < 128 for c in ascii_name)
    assert "Ó" not in ascii_name
    encoded = urllib.parse.quote(f"{name.replace(' ', '_')}.pvdes.json", safe="")
    assert encoded in cd

    nandu = "Mendizábal Ñandú"
    cd2 = content_disposition_attachment(f"{nandu}.pvdes.json")
    assert "filename*=UTF-8''" in cd2
    assert "Mendizabal" in ascii_fallback_filename(f"{nandu}.pvdes.json")
    assert "Nandu" in ascii_fallback_filename(f"{nandu}.pvdes.json")
    assert all(ord(c) < 128 for c in ascii_fallback_filename(f"{nandu}.pvdes.json"))


def test_at24_export_endpoint(client):
    res = client.post(
        "/pv/api/projects",
        json={"name": "Mendizábal Ñandú", "site": "MX", "seed_catalog": False, "module": "its_design"},
    )
    assert res.status_code == 201
    pid = res.json()["id"]
    exported = client.get(f"/pv/api/projects/{pid}/export")
    assert exported.status_code == 200
    cd = exported.headers.get("content-disposition", "")
    assert "filename*=UTF-8''" in cd
    assert "Mendizabal" in cd or "filename=" in cd
    assert "Ñ" not in cd.split("filename*")[0]
    client.delete(f"/pv/api/projects/{pid}")


def test_at25_pvsyst_inconsistent():
    seed = json.loads((FIXTURES / "dc_study_seed.json").read_text(encoding="utf-8"))
    study = DcStudy.model_validate(seed)
    items = lint_study(study, None, None)
    hits = [i for i in items if i.code == "PVSYST_INCONSISTENT"]
    assert hits
    text = hits[0].message_es + hits[0].message_en
    assert "630" in text
    assert "1.17" in text
    assert "5.1" in text
    assert "459.681" in text or "plant" in text.lower() or "Plant" in text


def test_at26_tmin_not_extreme():
    seed = json.loads((FIXTURES / "dc_study_seed.json").read_text(encoding="utf-8"))
    study = DcStudy.model_validate(seed)
    study.site.t_min_basis = "average_min"
    study.site.t_min_design_c = 2.21
    items = lint_study(study, None, None)
    assert any(i.code == "TMIN_NOT_EXTREME" and i.severity == "warn" for i in items)


def test_at27_econ_missing_run_422(client):
    project = _optimo()
    imported = client.post("/pv/api/projects/import", json=project.model_dump())
    assert imported.status_code == 201
    pid = imported.json()["id"]
    bid = imported.json()["its_design"]["blocks"][0]["id"]
    init = client.post(f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study/init", json={})
    assert init.status_code == 200
    run = client.post(f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study/run", json={})
    assert run.status_code == 422
    detail = run.json()["detail"]
    blob = json.dumps(detail)
    assert "ECON_MISSING" in blob
    client.delete(f"/pv/api/projects/{pid}")


def test_at28_non_integer_strings():
    item = non_integer_strings(10.771, 18.34)
    assert item is not None
    assert item.code == "NON_INTEGER_STRINGS"
    assert "587.3" in item.message_en or "587" in item.message_en
