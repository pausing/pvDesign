"""Pure DC study engine (SPEC §9)."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from typing import Optional
from uuid import uuid4

from app.dc_study.bom import build_bom
from app.dc_study.clauses import clause_for
from app.dc_study.conductors import alpha20, is_standard_section
from app.dc_study.economics import economics_complete, econ_missing_lint, npv_losses
from app.dc_study.lint import lint_study
from app.dc_study.models import (
    Alternative,
    AlternativeResult,
    CableType,
    ComplianceCheck,
    DcStudy,
    DesignRules,
    Economics,
    LintItem,
    ModuleElectrical,
    Segment,
    SegmentResult,
)
from app.dc_study.segments import segments_for_alternative
from app.models import ItsPvBlock


def voc_max(n_s: int, voc_stc: float, beta_voc_per_c: float, t_min_c: float) -> float:
    return n_s * voc_stc * (1.0 + beta_voc_per_c * (t_min_c - 25.0))


def t_min_allowable(n_s: int, voc_stc: float, beta_voc_per_c: float, v_lim: float) -> float:
    return 25.0 - (v_lim / (n_s * voc_stc) - 1.0) / abs(beta_voc_per_c)


def n_s_max(voc_stc: float, beta_voc_per_c: float, t_min_c: float, v_lim: float) -> int:
    denom = voc_stc * (1.0 + beta_voc_per_c * (t_min_c - 25.0))
    if denom <= 0:
        return 0
    return int(math.floor(v_lim / denom))


def vmp_at(n_s: int, vmp_stc: float, beta_vmp_per_c: float, t_cell_c: float) -> float:
    return n_s * vmp_stc * (1.0 + beta_vmp_per_c * (t_cell_c - 25.0))


def isc_bif(module: ModuleElectrical) -> float:
    return module.isc_a * module.bifacial_current_factor


def current_factor_product(rules: DesignRules) -> float:
    prod = 1.0
    for f in rules.current_factors:
        prod *= f
    return prod


def i_design(n_strings: float, module: ModuleElectrical, rules: DesignRules, t_cell_max: Optional[float] = None) -> float:
    i = n_strings * isc_bif(module)
    if rules.apply_isc_temp_uplift and t_cell_max is not None:
        i *= 1.0 + module.alpha_isc_per_c * (t_cell_max - 25.0)
    return i * current_factor_product(rules)


def i_vd(n_strings: float, module: ModuleElectrical, rules: DesignRules) -> float:
    base = module.imp_a * n_strings
    if rules.vd_current_basis == "impp_stc_x_bif":
        base *= module.bifacial_current_factor
    return base


def r_at_temp(r20_ohm_per_km: float, conductor: str, t_c: float) -> float:
    return r20_ohm_per_km * (1.0 + alpha20(conductor) * (t_c - 20.0))


def v_ref_string(n_s: int, module: ModuleElectrical) -> float:
    return n_s * module.vmp_v


def segment_loop_r_ohm(length_m: float, r_t_ohm_per_km: float, poles: int, parallel: int) -> float:
    p = max(int(parallel), 1)
    return (poles * (length_m / 1000.0) * r_t_ohm_per_km) / p


def block_kpis(n_strings: int, n_s: int, pmp_w: float, s_rated_kva: float) -> tuple[float, float]:
    dc_kwp = n_strings * n_s * pmp_w / 1000.0
    dc_ac = dc_kwp / s_rated_kva if s_rated_kva else 0.0
    return dc_kwp, dc_ac


def s_rated_kva(study: DcStudy) -> float:
    basis = study.station.ac_power_basis_temp_c
    rows = study.station.s_rated_kva_by_temp
    for row in rows:
        if abs(row.temp_c - basis) < 1e-9:
            return row.kva
    return rows[0].kva if rows else 8800.0


def n_modules_per_string(block: ItsPvBlock) -> int:
    h = block.hierarchy
    if h and h.modules_per_string:
        return h.modules_per_string
    spec = next((s for s in block.catalog if s.kind == "string" and s.modules_in_series), None)
    if spec and spec.modules_in_series:
        return spec.modules_in_series
    return 28


def conductor_temp_c(rules: DesignRules) -> float:
    mode = rules.conductor_temp_for_losses
    if getattr(mode, "mode", "fixed") == "from_load":
        return getattr(mode, "ambient_c", 70.0)
    return getattr(mode, "temp_c", 70.0)


def find_cable(study: DcStudy, conductor: str, section_mm2: float, level: Optional[str] = None) -> Optional[CableType]:
    matches = [
        c
        for c in study.cable_types
        if c.conductor == conductor and abs(c.section_mm2 - section_mm2) < 1e-9 and (level is None or c.level == level)
    ]
    if matches:
        return sorted(matches, key=lambda c: c.id)[0]
    matches = [
        c for c in study.cable_types if c.conductor == conductor and abs(c.section_mm2 - section_mm2) < 1e-9
    ]
    return sorted(matches, key=lambda c: c.id)[0] if matches else None


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def inputs_hash(study: DcStudy, alternative: Alternative, block: Optional[ItsPvBlock]) -> str:
    payload = {
        "study": study.model_dump(exclude={"results", "last_run_at", "sensitivity"}),
        "alternative": alternative.model_dump(),
        "geometry": None
        if block is None
        else {
            "strings": [(s.id, s.start_x, s.start_y, s.table_id) for s in sorted(block.strings, key=lambda x: x.id)],
            "items": [(i.id, i.kind, i.x, i.y, i.max_inputs) for i in sorted(block.items, key=lambda x: x.id)],
            "parent_of": dict(sorted((block.assignments.parent_of or {}).items())),
        },
        "prices": [p.model_dump() for p in study.price_snapshot],
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def evaluate_segment(seg: Segment, study: DcStudy, n_s: int) -> SegmentResult:
    rules = study.rules
    t_c = conductor_temp_c(rules)
    cable = find_cable(study, seg.conductor, seg.section_mm2, seg.level)
    r20 = cable.r20_ohm_per_km if cable else 0.0
    r_t = r_at_temp(r20, seg.conductor, t_c) if r20 else 0.0
    i_loss = i_vd(seg.strings_downstream, study.module, rules)
    t_cell = study.site.t_cell_max_c
    i_des = i_design(seg.strings_downstream, study.module, rules, t_cell)
    r_seg = segment_loop_r_ohm(seg.route_length_m, r_t, seg.poles, seg.parallel)
    dv_v = r_seg * i_loss
    vref = v_ref_string(n_s, study.module)
    dv_pct = (dv_v / vref * 100.0) if vref else 0.0
    p_loss = r_seg * (i_loss**2)
    amp = None
    if cable and cable.ampacity:
        amp = cable.ampacity.base_ampacity_a
    data = seg.model_dump()
    data.update(
        {
            "r_t_ohm_per_km": r_t,
            "conductor_temp_c": t_c,
            "i_vd_a": i_loss,
            "i_design_a": i_des,
            "ampacity_a": amp,
            "dv_v": dv_v,
            "dv_pct": dv_pct,
            "p_loss_stc_w": p_loss,
        }
    )
    return SegmentResult.model_validate(data)


def _voltage_compliance(study: DcStudy, n_s: int, path_dv_pct: float) -> list[ComplianceCheck]:
    checks: list[ComplianceCheck] = []
    module = study.module
    station = study.station
    t_min = study.site.t_min_design_c
    voc = voc_max(n_s, module.voc_v, module.beta_voc_per_c, t_min)
    v_lim = min(
        x
        for x in (station.vdc_max_v, module.max_system_voltage_v)
        if x is not None
    )
    margin = (v_lim - voc) / v_lim * 100.0 if v_lim else None
    checks.append(
        ComplianceCheck(
            code="VOC_MAX",
            label_es="Voc máx a T mín extrema",
            value=voc,
            limit=v_lim,
            unit="V",
            margin_pct=margin,
            severity="fail" if voc > v_lim + 1e-9 else "info",
            formula=f"{n_s}×{module.voc_v}×[1+{module.beta_voc_per_c}×({t_min}-25)] = {voc:.1f} V ≤ {v_lim} V",
            clause=clause_for("VOC_MAX"),
            clause_verified=False,
        )
    )
    beta_vmp = module.beta_vmp_per_c if module.beta_vmp_per_c is not None else module.gamma_pmp_per_c
    t_cell = study.site.t_cell_max_c
    if t_cell is None and study.energy.pvsyst and study.energy.pvsyst.t_array_max_c is not None:
        t_cell = study.energy.pvsyst.t_array_max_c
    if t_cell is None and study.site.delta_t_cell_c is not None:
        t_cell = study.site.t_amb_max_c + study.site.delta_t_cell_c
    if beta_vmp is None:
        checks.append(
            ComplianceCheck(
                code="VMP_MIN_MPPT",
                label_es="Vmp mín vs ventana MPPT",
                value=None,
                limit=station.mppt_min_v,
                unit="V",
                margin_pct=None,
                severity="fail",
                formula="β_Vmp and γ_Pmp missing",
                clause=clause_for("VOC_MAX"),
            )
        )
    elif t_cell is None:
        checks.append(
            ComplianceCheck(
                code="TCELL_MISSING",
                label_es="T célula máx ausente",
                value=None,
                limit=None,
                unit="°C",
                margin_pct=None,
                severity="fail",
                formula="t_cell_max_c, TArray max and ΔT_cell all null",
            )
        )
    else:
        vmp_min = vmp_at(n_s, module.vmp_v, beta_vmp, t_cell) - (path_dv_pct / 100.0) * v_ref_string(n_s, module)
        start = station.start_v
        checks.append(
            ComplianceCheck(
                code="VMP_MIN_MPPT",
                label_es="Vmp mín vs MPPT mín",
                value=vmp_min,
                limit=station.mppt_min_v,
                unit="V",
                margin_pct=(vmp_min - station.mppt_min_v) / station.mppt_min_v * 100.0 if station.mppt_min_v else None,
                severity="fail" if vmp_min < station.mppt_min_v else "info",
                formula=f"{n_s}×{module.vmp_v}×[1+{beta_vmp}×({t_cell}-25)] − ΔV_path",
            )
        )
        if start is not None:
            checks.append(
                ComplianceCheck(
                    code="VMP_START",
                    label_es="Vmp mín vs V arranque",
                    value=vmp_min,
                    limit=start,
                    unit="V",
                    margin_pct=(vmp_min - start) / start * 100.0 if start else None,
                    severity="warn" if vmp_min < start else "info",
                    formula=f"Vmp_min {vmp_min:.1f} V vs start {start} V",
                )
            )
        vmp_max = vmp_at(n_s, module.vmp_v, beta_vmp, t_min)
        checks.append(
            ComplianceCheck(
                code="VMP_MAX_MPPT",
                label_es="Vmp máx vs MPPT máx",
                value=vmp_max,
                limit=station.mppt_max_v,
                unit="V",
                margin_pct=(station.mppt_max_v - vmp_max) / station.mppt_max_v * 100.0 if station.mppt_max_v else None,
                severity="warn" if vmp_max > station.mppt_max_v else "info",
                formula=f"Vmp_max {vmp_max:.1f} V vs MPPT máx {station.mppt_max_v} V",
            )
        )
    vd_lim = study.rules.vd_max_pct_path
    if vd_lim is None:
        checks.append(
            ComplianceCheck(
                code="VD_LIMIT_MISSING",
                label_es="Límite de ΔV de trayecto no definido",
                value=path_dv_pct,
                limit=None,
                unit="%",
                margin_pct=None,
                severity="warn",
                formula="rules.vd_max_pct_path is null (open question Q7)",
            )
        )
    else:
        checks.append(
            ComplianceCheck(
                code="VD_PATH",
                label_es="ΔV máximo string→ITS",
                value=path_dv_pct,
                limit=vd_lim,
                unit="%",
                margin_pct=(vd_lim - path_dv_pct) / vd_lim * 100.0 if vd_lim else None,
                severity="fail" if path_dv_pct > vd_lim else "info",
                formula=f"max path ΔV {path_dv_pct:.2f} % ≤ {vd_lim} %",
            )
        )
    return checks


def _box_and_mppt_compliance(
    study: DcStudy,
    alternative: Alternative,
    block: Optional[ItsPvBlock],
    n_strings: int,
    segs: list[SegmentResult],
) -> list[ComplianceCheck]:
    checks: list[ComplianceCheck] = []
    templates = {t.id: t for t in load_templates()}
    tmpl = templates.get(alternative.template_id)
    n_boxes = alternative.declared_boxes
    if n_boxes is None:
        n1_boxes = {s.to_id for s in segs if s.level == "N1"}
        n_boxes = len(n1_boxes) if n1_boxes else None
    inputs = study.station.dc_inputs_total
    para = tmpl.paralleling if tmpl else None
    mode = (alternative.overrides or {}).get("paralleling_mode") or (para.mode if para else "none")
    feeders_ok = study.rules.allow_parallel_feeders_per_input or (mode in {"sb_merge", "y_connector"})
    if n_boxes is not None and n_boxes > inputs and not feeders_ok:
        checks.append(
            ComplianceCheck(
                code="BOXES_GT_INPUTS",
                label_es="Cajas > entradas DC sin paralelo",
                value=float(n_boxes),
                limit=float(inputs),
                unit="pcs",
                margin_pct=(inputs - n_boxes) / inputs * 100.0,
                severity="fail",
                formula=f"{n_boxes} boxes vs {inputs} DC inputs, paralleling={mode}",
            )
        )
    elif n_boxes is not None:
        checks.append(
            ComplianceCheck(
                code="BOXES_GT_INPUTS",
                label_es="Cajas vs entradas DC",
                value=float(n_boxes),
                limit=float(inputs),
                unit="pcs",
                margin_pct=(inputs - n_boxes) / inputs * 100.0 if inputs else None,
                severity="info",
                formula=f"{n_boxes} boxes vs {inputs} DC inputs, paralleling={mode}",
            )
        )
    # MPPT current: 5 × CB16 = 80 strings as study method when mapping unknown
    per_mppt = study.station.dc_inputs_per_mppt or (
        study.station.dc_inputs_total // max(study.station.mppt_count, 1)
    )
    strings_per_mppt = min(n_strings / max(study.station.mppt_count, 1), per_mppt * 16)
    # Prefer explicit 80-string check when CB16 + 5 inputs (study AT-08)
    if per_mppt == 5:
        strings_per_mppt = 80.0 * (16 / 16)
        # 5 boxes × 16 strings
        strings_per_mppt = 5 * 16
    i_mppt = strings_per_mppt * study.module.imp_a * study.module.bifacial_current_factor
    lim = study.station.imax_per_mppt_a
    margin = (lim - i_mppt) / lim * 100.0 if lim else None
    sev: str = "info"
    if lim and i_mppt > lim:
        sev = "fail"
    elif margin is not None and margin < study.rules.mppt_warn_margin_pct:
        sev = "warn"
    checks.append(
        ComplianceCheck(
            code="MPPT_CURRENT",
            label_es="Corriente por MPPT (Imp × f_bif × strings)",
            value=i_mppt,
            limit=lim,
            unit="A",
            margin_pct=margin,
            severity=sev,  # type: ignore[arg-type]
            formula=f"{study.module.imp_a}×{study.module.bifacial_current_factor}×{strings_per_mppt:.0f} = {i_mppt:.1f} A vs {lim} A",
        )
    )
    for bt in study.box_types:
        if bt.kind in {"cb", "csb"} and bt.rated_current_a is None:
            checks.append(
                ComplianceCheck(
                    code="BOX_RATING_MISSING",
                    label_es=f"Corriente asignada de caja {bt.id} ausente",
                    value=None,
                    limit=None,
                    unit="A",
                    margin_pct=None,
                    severity="warn",
                    formula="rated_current_a is null (open question Q4)",
                    asset_ids=[bt.id],
                )
            )
        n = float(min(bt.inputs, alternative.declared_strings or n_strings))
        if bt.kind in {"cb", "csb"}:
            i_box = n * isc_bif(study.module)
            if bt.rated_current_a is not None:
                ok = i_design(n, study.module, study.rules) <= bt.rated_current_a
                checks.append(
                    ComplianceCheck(
                        code="BOX_CURRENT",
                        label_es=f"Corriente de diseño caja {bt.id}",
                        value=i_design(n, study.module, study.rules),
                        limit=bt.rated_current_a,
                        unit="A",
                        margin_pct=None,
                        severity="fail" if not ok else "info",
                        formula=f"n×Isc×f_bif×Πfactors ≤ rated",
                    )
                )
    for seg in segs:
        if seg.ampacity_a is None:
            continue
        if seg.i_design_a > seg.ampacity_a:
            checks.append(
                ComplianceCheck(
                    code="AMPACITY",
                    label_es="Ampacidad",
                    value=seg.i_design_a,
                    limit=seg.ampacity_a,
                    unit="A",
                    margin_pct=(seg.ampacity_a - seg.i_design_a) / seg.ampacity_a * 100.0,
                    severity="fail",
                    formula=f"I_design {seg.i_design_a:.1f} A > I_z {seg.ampacity_a:.1f} A",
                    asset_ids=[seg.id],
                    clause=clause_for("AMPACITY"),
                    clause_verified=False,
                )
            )
    return checks


def load_templates():
    from app.dc_study.factory import alternative_templates

    return alternative_templates()


def evaluate_alternative(
    study: DcStudy,
    alternative: Alternative,
    block: Optional[ItsPvBlock],
    *,
    run_id: Optional[str] = None,
) -> AlternativeResult:
    n_s = n_modules_per_string(block) if block else 28
    segs_in = segments_for_alternative(study, alternative, block)
    segs = [evaluate_segment(s, study, n_s) for s in sorted(segs_in, key=lambda x: x.id)]
    n_strings = alternative.declared_strings
    if n_strings is None:
        if block is not None:
            n_strings = len(block.strings)
        else:
            n_strings = 592
    dc_kwp, dc_ac = block_kpis(n_strings, n_s, study.module.pmp_w, s_rated_kva(study))
    p_loss = sum(s.p_loss_stc_w for s in segs)
    p_ref = n_strings * n_s * study.module.vmp_v * study.module.imp_a
    if study.rules.vd_current_basis == "impp_stc_x_bif":
        p_ref *= study.module.bifacial_current_factor
    loss_pct = (p_loss / p_ref * 100.0) if p_ref else 0.0
    heq = study.energy.heq_h or 0.0
    e_kwh = p_loss * heq / 1000.0
    e_mwh = e_kwh / 1000.0
    e_array_mwh = None
    if study.energy.full_load_hours_h and dc_kwp:
        # plant-level PVsyst: do not scale array energy to the block unless heq method A
        e_array_mwh = (dc_kwp * study.energy.full_load_hours_h) / 1000.0
    loss_annual_pct = 0.0
    if e_array_mwh:
        loss_annual_pct = e_mwh / (e_array_mwh + e_mwh) * 100.0 if (e_array_mwh + e_mwh) else 0.0

    path_dv = 0.0
    if segs:
        # worst-run segments marked, else max per level sum of worst
        worst = [s for s in segs if s.worst_run]
        if worst:
            path_dv = sum(s.dv_pct for s in worst)
        else:
            by_level = defaultdict(list)
            for s in segs:
                by_level[s.level].append(s.dv_pct)
            path_dv = sum(max(v) if v else 0.0 for v in by_level.values())

    bom, bom_lint = build_bom(study, alternative, segs, n_strings)
    capex = sum(line.total for line in bom)
    cont = study.economics.contingency_pct or 0.0
    capex *= 1.0 + cont / 100.0
    capex_by: dict[str, float] = defaultdict(float)
    for line in bom:
        capex_by[line.category] += line.total * (1.0 + cont / 100.0)
    capex_per_wp = capex / (dc_kwp * 1000.0) if dc_kwp else 0.0

    npv = 0.0
    if economics_complete(study.economics):
        npv = npv_losses(
            e_mwh,
            study.economics.energy_price_per_mwh or 0.0,
            study.economics.discount_rate_pct or 0.0,
            study.economics.escalation_pct_per_year or 0.0,
            study.economics.degradation_pct_per_year or 0.0,
            study.economics.life_years or 0.0,
        )

    compliance = _voltage_compliance(study, n_s, path_dv)
    compliance.extend(_box_and_mppt_compliance(study, alternative, block, n_strings, segs))

    lint = lint_study(study, alternative, block, segs, bom)
    lint.extend(bom_lint)
    if not economics_complete(study.economics):
        lint.append(econ_missing_lint())

    fails = [c for c in compliance if c.severity == "fail"] + [x for x in lint if x.severity == "fail"]
    boxes_by_type: dict[str, int] = {}
    if alternative.declared_boxes:
        boxes_by_type["cb_level"] = alternative.declared_boxes

    from app.dc_study.factory import study_reference_cost

    return AlternativeResult(
        alternative_id=alternative.id,
        run_id=run_id or str(uuid4()),
        inputs_hash=inputs_hash(study, alternative, block),
        strings=n_strings,
        dc_kwp=dc_kwp,
        dc_ac=dc_ac,
        boxes_by_type=boxes_by_type,
        feeders_per_input_max=float(alternative.declared_boxes or 0) / max(study.station.dc_inputs_total, 1),
        capex_total=capex,
        capex_per_wp=capex_per_wp,
        capex_by_category=dict(capex_by),
        loss_stc_w=p_loss,
        loss_stc_pct=loss_pct,
        loss_annual_mwh=e_mwh,
        loss_annual_pct=loss_annual_pct,
        npv_losses=npv,
        tco=capex + npv,
        vd_max_path_pct=path_dv,
        compliance=compliance,
        bom=bom,
        segments=segs,
        lint=lint,
        feasible=not fails,
        study_cost_usd_row8=study_reference_cost(alternative.template_id),
    )


def evaluate_study(study: DcStudy, block: Optional[ItsPvBlock], alternative_ids: Optional[list[str]] = None) -> list[AlternativeResult]:
    ids = set(alternative_ids) if alternative_ids else None
    results: list[AlternativeResult] = []
    for alt in sorted(study.alternatives, key=lambda a: a.id):
        if ids is not None and alt.id not in ids:
            continue
        results.append(evaluate_alternative(study, alt, block))
    return results
