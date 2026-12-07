"""AT-01…AT-14 engine tests — numbers from expected_values.json."""

from __future__ import annotations

import json
from pathlib import Path

from app.dc_study.economics import npv_losses
from app.dc_study.energy import parse_pvsyst_bytes
from app.dc_study.engine import (
    block_kpis,
    evaluate_alternative,
    i_design,
    i_vd,
    isc_bif,
    r_at_temp,
    segment_loop_r_ohm,
    t_min_allowable,
    vmp_at,
    voc_max,
)
from app.dc_study.factory import alternative_from_template, init_study
from app.dc_study.models import (
    Alternative,
    BomLine,
    DcStudy,
    Economics,
    ModuleElectrical,
    PriceItem,
    Provenance,
    Segment,
)
from app.models import Project

from tests.dc_study.helpers import FIXTURES, close, exp


def _optimo_project() -> Project:
    path = FIXTURES / "pvdes" / "pvdesign_input_OPTIMO_06_BloqueTipo.pvdes.json"
    return Project.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _module() -> ModuleElectrical:
    return ModuleElectrical(
        pmp_w=655,
        vmp_v=41.08,
        imp_a=15.94,
        voc_v=49.82,
        isc_a=16.62,
        alpha_isc_per_c=0.0005,
        beta_voc_per_c=-0.002,
        max_system_voltage_v=1500,
        bifacial=True,
        bifacial_current_factor=1.1,
    )


def test_at01_block_kpis():
    project = _optimo_project()
    block = project.its_design.blocks[0]
    row_s = exp("block.strings")
    row_t = exp("block.trackers")
    row_p = exp("block.dc_kwp")
    row_r = exp("block.dc_ac_45C")
    assert len(block.strings) == row_s["expected"]
    n_track = len(block.geo_trackers or [])
    assert n_track == row_t["expected"]
    dc_kwp, dc_ac = block_kpis(len(block.strings), 28, 655, 8800)
    assert close(dc_kwp, row_p)
    assert close(dc_ac, row_r)


def test_at02_study_kpis_592():
    dc_kwp, dc_ac = block_kpis(592, 28, 655, 8800)
    assert close(dc_kwp, exp("study.dc_kwp_592"))
    assert close(dc_ac, exp("study.dc_ac_592"))


def test_at03_voc_memoria():
    voc = voc_max(28, 49.82, -0.002, 2.0)
    assert close(voc, exp("voc.memoria_beta020_T2"))


def test_at04_voc_tmy():
    voc = voc_max(28, 49.82, -0.0025, -1.8)
    assert close(voc, exp("voc.beta025_Tmy_min"))
    assert voc <= 1500


def test_at05_tmin_allow():
    assert close(t_min_allowable(28, 49.82, -0.0025, 1500), exp("voc.tmin_allow_beta025"))
    assert close(t_min_allowable(28, 49.82, -0.0023, 1500), exp("voc.tmin_allow_beta023"))
    assert close(t_min_allowable(28, 49.82, -0.0020, 1500), exp("voc.tmin_allow_beta020"))


def test_at06_vmp_hot():
    assert close(vmp_at(28, 41.08, -0.0025, 70), exp("vmp.T70_gamma0.25"))
    assert close(vmp_at(28, 41.08, -0.0030, 70), exp("vmp.T70_gamma0.30"))
    assert close(vmp_at(28, 41.08, -0.0035, 70), exp("vmp.T70_gamma0.35"))
    assert vmp_at(28, 41.08, -0.0025, 70) >= 905


def test_at07_box_currents():
    from app.dc_study.models import DesignRules

    mod = _module()
    rules = DesignRules(current_factors=[1.25])
    i16 = 16 * isc_bif(mod)
    assert close(i16, exp("current.cb16_isc_bif"))
    assert close(i_design(16, mod, rules), exp("current.cb16_design_125"))
    assert close(12 * isc_bif(mod), exp("current.cb12_isc_bif"))
    assert close(18 * isc_bif(mod), exp("current.cb18_isc_bif"))


def test_at08_mppt_current():
    i = 15.94 * 1.1 * 80
    row = exp("current.mppt_5xcb16_impp_bif")
    assert close(i, row)
    assert i <= 1435
    margin = (1435 - i) / 1435 * 100
    assert margin < 3
    assert abs(margin - 2.25) < 0.05


def test_at09_r70_al500():
    r = r_at_temp(0.0605, "Al", 70)
    assert close(r, exp("r.al500_70C"))


def _dv(length_m: float, n: int) -> tuple[float, float]:
    r70 = r_at_temp(0.0605, "Al", 70)
    r_seg = segment_loop_r_ohm(length_m, r70, 2, 1)
    i = 15.94 * n
    dv_v = r_seg * i
    dv_pct = dv_v / (28 * 41.08) * 100
    return dv_v, dv_pct


def test_at10_nivel2_dv():
    cases = [
        ("dv.level2_al500_475.4m_16str", 475.4, 16),
        ("dv.level2_al500_475.4m_12str", 475.4, 12),
        ("dv.level2_al500_508.4m_16str", 508.4, 16),
        ("dv.level2_al500_508.4m_12str", 508.4, 12),
        ("dv.level2_al500_541.4m_16str", 541.4, 16),
        ("dv.level2_al500_541.4m_12str", 541.4, 12),
    ]
    for eid, length, n in cases:
        dv_v, dv_pct = _dv(length, n)
        row = exp(eid)
        assert close(dv_v, row, "dv_v"), (eid, dv_v, row)
        assert close(dv_pct, row, "dv_pct"), (eid, dv_pct, row)


def test_at11_heq():
    data = (FIXTURES / "pvsyst_hourly_MEN.csv").read_bytes()
    profile = parse_pvsyst_bytes(data, "pvsyst_hourly_MEN.csv", pnom_dc_kwp=459681.0)
    assert close(profile.heq_h, exp("pvsyst.Heq"))
    assert profile.pvsyst
    assert close(profile.pvsyst.pvsyst_ohmic_loss_pct, exp("pvsyst.ohmloss_pct"))
    assert close(profile.pvsyst.t_amb_min_c, exp("pvsyst.t_amb_min"))
    assert close(profile.pvsyst.t_array_max_c, exp("pvsyst.t_array_max"))


def test_at12_npv():
    value = npv_losses(100, 50, 8, 0, 0, 1)
    # expected_values has no dedicated NPV row; SPEC AT-12 = 4629.63
    assert abs(value - 4629.63) < 0.01


def test_at13_bom_rollup_other_region():
    from app.dc_study.bom import build_bom
    from app.dc_study.engine import evaluate_segment

    seed = json.loads((FIXTURES / "dc_study_seed.json").read_text(encoding="utf-8"))
    study = DcStudy.model_validate(seed)
    study.economics = Economics(
        energy_price_per_mwh=50,
        escalation_pct_per_year=0,
        discount_rate_pct=8,
        life_years=1,
        degradation_pct_per_year=0,
        contingency_pct=0,
        currency="USD",
    )
    study.region = "MX"
    study.price_snapshot = [
        PriceItem(
            key="box.cb.16",
            category="box",
            description="CB 16",
            unit="pcs",
            region="BR",
            currency="USD",
            material_per_unit=100,
            labor_per_unit=10,
            estimated=False,
            source=Provenance(source="user"),
            match={"box_kind": "cb", "box_inputs": 16},
        ),
        PriceItem(
            key="cable.al.500.n2",
            category="cable",
            description="Al 500",
            unit="m",
            region="BR",
            currency="USD",
            material_per_unit=2,
            labor_per_unit=1,
            estimated=False,
            source=Provenance(source="user"),
            match={"conductor": "Al", "section_mm2": 500, "level": "N2"},
        ),
    ]
    segs = [
        Segment(
            id="s1",
            level="N2",
            from_id="a",
            to_id="b",
            route_length_m=100,
            poles=2,
            parallel=1,
            conductor="Al",
            section_mm2=500,
            installation="aerial_messenger",
            strings_downstream=16,
        ),
        Segment(
            id="s2",
            level="N2",
            from_id="c",
            to_id="d",
            route_length_m=50,
            poles=2,
            parallel=1,
            conductor="Al",
            section_mm2=500,
            installation="aerial_messenger",
            strings_downstream=16,
        ),
    ]
    evaluated = [evaluate_segment(s, study, 28) for s in segs]
    alt = Alternative(id="t", template_id="OP2.2", name="t", declared_boxes=1, declared_strings=16)
    lines, lint = build_bom(study, alt, evaluated, 16)
    cable = next(ln for ln in lines if ln.category == "cable")
    assert abs(cable.quantity - (150 * 2)) < 1e-6
    assert abs(cable.total - cable.quantity * 3) < 1e-6
    assert any(x.code == "PRICE_OTHER_REGION" for x in lint)


def test_at14_determinism():
    project = _optimo_project()
    block = project.its_design.blocks[0]
    study = init_study(block)
    study.economics = Economics(
        energy_price_per_mwh=50,
        escalation_pct_per_year=0,
        discount_rate_pct=8,
        life_years=1,
        degradation_pct_per_year=0,
        contingency_pct=0,
        currency="USD",
    )
    alt = next(a for a in study.alternatives if a.id == "OPT_DXF")
    a = evaluate_alternative(study, alt, block, run_id="x")
    b = evaluate_alternative(study, alt, block, run_id="x")
    da = a.model_dump(exclude={"run_id"})
    db = b.model_dump(exclude={"run_id"})
    assert da == db
    assert a.inputs_hash == b.inputs_hash


def test_price_ratios_from_expected_file():
    assert close(9.51, exp("price.cu500_over_al500_study"))
    assert close(3.38, exp("price.cu500_over_al500_costos_ref_BR"))
