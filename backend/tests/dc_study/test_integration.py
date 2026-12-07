"""AT-40, AT-41, AT-43, AT-44, AT-47 plus house-rule grep."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from app.dc_study.export_xlsx import build_study_workbook
from app.dc_study.factory import alternative_from_template, init_study
from app.dc_study.models import Economics
from app.dc_study.engine import evaluate_study
from app.models import Project

from tests.dc_study.helpers import FIXTURES

REPO = Path(__file__).resolve().parents[3]
TEST_ECON = Economics(
    energy_price_per_mwh=50,
    escalation_pct_per_year=0,
    discount_rate_pct=8,
    life_years=25,
    degradation_pct_per_year=0,
    contingency_pct=0,
    currency="USD",
)


def _optimo() -> Project:
    path = FIXTURES / "pvdes" / "pvdesign_input_OPTIMO_06_BloqueTipo.pvdes.json"
    return Project.model_validate(json.loads(path.read_text(encoding="utf-8")))


def test_at40_opt_dxf_run(client):
    project = _optimo()
    imported = client.post("/pv/api/projects/import", json=json.loads(project.model_dump_json()))
    assert imported.status_code == 201
    pid = imported.json()["id"]
    bid = imported.json()["its_design"]["blocks"][0]["id"]
    init = client.post(f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study/init", json={})
    assert init.status_code == 200
    study = init.json()
    study["economics"] = TEST_ECON.model_dump()
    put = client.put(f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study", json=study)
    assert put.status_code == 200
    run = client.post(
        f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study/run",
        json={"alternative_ids": ["OPT_DXF"]},
    )
    assert run.status_code == 200, run.text
    result = run.json()[0]
    block = client.get(f"/pv/api/projects/{pid}/its-design/blocks/{bid}").json()
    cbs = [i for i in block["items"] if i["kind"] == "string_box"]
    sbs = [i for i in block["items"] if i["kind"] == "sectioning_box" and str(i.get("name", "")).startswith("SB")]
    its = [i for i in block["items"] if i["kind"] == "its"]
    assert len(cbs) == 40  # 26 CB + 14 C&SB
    assert len(sbs) == 26
    assert len(its) == 1
    codes = {c["code"] for c in result["compliance"]}
    assert "VOC_MAX" in codes
    assert "MPPT_CURRENT" in codes
    assert "VD_PATH" in codes or "VD_LIMIT_MISSING" in codes
    lint_codes = {c["code"] for c in result["lint"]}
    assert "ORPHAN_STRINGS" in lint_codes
    client.delete(f"/pv/api/projects/{pid}")


def test_at41_autofix_orphans(client):
    project = _optimo()
    imported = client.post("/pv/api/projects/import", json=json.loads(project.model_dump_json()))
    pid = imported.json()["id"]
    bid = imported.json()["its_design"]["blocks"][0]["id"]
    client.post(f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study/init", json={})
    fix = client.post(
        f"/pv/api/projects/{pid}/its-design/blocks/{bid}/dc-study/fix",
        json={"code": "ORPHAN_STRINGS"},
    )
    assert fix.status_code == 200, fix.text
    block = fix.json()["block"]
    parent = block["assignments"]["parent_of"]
    unassigned = [s["id"] for s in block["strings"] if s["id"] not in parent]
    assert unassigned == []
    from collections import Counter

    boxes = {i["id"]: i.get("max_inputs") or 16 for i in block["items"] if i["kind"] == "string_box"}
    counts = Counter(parent.get(s["id"]) for s in block["strings"])
    for box_id, n in counts.items():
        if box_id in boxes:
            assert n <= boxes[box_id] or n <= 16
    client.delete(f"/pv/api/projects/{pid}")


def test_at43_eight_study_templates():
    project = _optimo()
    block = project.its_design.blocks[0]
    study = init_study(block)
    study.economics = TEST_ECON
    ids = ["OP1", "OP2.1", "OP2.1a", "OP2.2", "OP2.2a", "OP3.1", "OP3.1a", "OP3.2"]
    study.alternatives = [alternative_from_template(i) for i in ids]
    results = evaluate_study(study, block, ids)
    assert len(results) == 8
    for r in results:
        assert r.alternative_id in ids
        # study cost is reference only
        assert r.study_cost_usd_row8 is None or r.study_cost_usd_row8 > 0


def test_at44_xlsx_export():
    project = _optimo()
    block = project.its_design.blocks[0]
    study = init_study(block)
    study.economics = TEST_ECON
    results = evaluate_study(study, block, ["OP2.2", "OPT_DXF"])
    data = build_study_workbook(study, results, block)
    from openpyxl import load_workbook
    import io

    wb = load_workbook(io.BytesIO(data))
    names = wb.sheetnames
    assert "Resumen" in names
    assert "Supuestos" in names
    assert "Precios" in names
    assert "Cumplimiento" in names
    assert "Observaciones" in names
    forbidden_formula = ("XLOOKUP", "LET(", "LAMBDA(")
    forbidden_header = "USD/MWp"
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=1):
            for cell in row:
                assert forbidden_header not in str(cell.value or "")
        for row in ws.iter_rows():
            for cell in row:
                text = str(cell.value or "")
                for tok in forbidden_formula:
                    assert tok not in text
                low = text.lower()
                assert "trunk" not in low
                assert "troncal" not in low


def test_at47_roundtrip_without_dc_study(client):
    project = _optimo()
    raw = json.loads(project.model_dump_json())
    for b in raw["its_design"]["blocks"]:
        b.pop("dc_study", None)
    assert "dc_study" not in json.dumps(raw["its_design"]["blocks"][0])
    imported = client.post("/pv/api/projects/import", json=raw)
    assert imported.status_code == 201
    pid = imported.json()["id"]
    fetched = client.get(f"/pv/api/projects/{pid}").json()
    dumped = json.dumps(fetched)
    # optional field omitted when null
    assert '"dc_study"' not in dumped or fetched["its_design"]["blocks"][0].get("dc_study") in (None, {})
    block = fetched["its_design"]["blocks"][0]
    assert "dc_study" not in block or block.get("dc_study") is None
    client.delete(f"/pv/api/projects/{pid}")


def test_no_level2_synonym_in_source():
    roots = [REPO / "backend" / "app", REPO / "frontend" / "src", REPO / "docs" / "dc_study"]
    pat = re.compile(r"trunk|troncal", re.I)
    hits = []
    skip = {".png", ".dxf", ".xlsx", ".csv"}
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.is_dir() or path.suffix.lower() in skip:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except Exception:
                continue
            if pat.search(text):
                hits.append(str(path.relative_to(REPO)))
    assert hits == []
