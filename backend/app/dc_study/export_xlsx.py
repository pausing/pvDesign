"""Spanish Excel export for Estudio DC (plain values + SUM only)."""

from __future__ import annotations

import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from app.dc_study.clauses import CLAUSES
from app.dc_study.models import AlternativeResult, DcStudy
from app.models import ItsPvBlock

HEADER_FILL = PatternFill("solid", fgColor="D54500")
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF")
BODY_FONT = Font(name="Calibri")
VERIFY_FILL = PatternFill("solid", fgColor="FFF3CD")


def _header(ws, row: int, cols: list[str]) -> None:
    for i, title in enumerate(cols, start=1):
        cell = ws.cell(row, i, title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}1"


def _autosize(ws, n: int) -> None:
    for i in range(1, n + 1):
        ws.column_dimensions[get_column_letter(i)].width = 22


def build_study_workbook(study: DcStudy, results: list[AlternativeResult], block: ItsPvBlock | None = None) -> bytes:
    wb = Workbook()
    # Resumen
    ws = wb.active
    ws.title = "Resumen"
    cols = [
        "#",
        "Alternativa",
        "Arquetipo",
        "Strings",
        "kWp",
        "DC/AC",
        "Cajas",
        "CAPEX USD",
        "USD/Wp",
        "Pérd. STC %",
        "MWh/año",
        "VPN pérdidas",
        "TCO",
        "ΔV máx %",
        "Cumple",
        "Precios ⚠",
        "Costo estudio (ref.) USD",
    ]
    _header(ws, 1, cols)
    ranked = sorted(results, key=lambda r: (not r.feasible, r.tco, r.alternative_id))
    for i, r in enumerate(ranked, start=1):
        fails = sum(1 for c in r.compliance if c.severity == "fail") + sum(1 for c in r.lint if c.severity == "fail")
        warns = sum(1 for c in r.compliance if c.severity == "warn") + sum(1 for c in r.lint if c.severity == "warn")
        est = sum(ln.total for ln in r.bom if ln.estimated_price)
        share = (est / r.capex_total * 100.0) if r.capex_total else 0.0
        alt = next((a for a in study.alternatives if a.id == r.alternative_id), None)
        ws.append(
            [
                i,
                r.alternative_id,
                alt.template_id if alt else "",
                r.strings,
                round(r.dc_kwp, 2),
                round(r.dc_ac, 4),
                r.boxes_by_type.get("cb_level", sum(r.boxes_by_type.values())),
                round(r.capex_total, 2),
                round(r.capex_per_wp, 6),
                round(r.loss_stc_pct, 2),
                round(r.loss_annual_mwh, 3),
                round(r.npv_losses, 2),
                round(r.tco, 2),
                round(r.vd_max_path_pct, 2),
                "✖" if fails else ("⚠" if warns else "✓"),
                round(share, 1),
                r.study_cost_usd_row8,
            ]
        )
    if ranked:
        last = 1 + len(ranked)
        ws.cell(last + 1, 8, f"=SUM(H2:H{last})")
        ws.cell(last + 1, 8).font = Font(name="Calibri", bold=True)
    _autosize(ws, len(cols))

    # Supuestos
    su = wb.create_sheet("Supuestos")
    _header(su, 1, ["Grupo", "Campo", "Valor", "Unidad", "Procedencia", "Verify"])
    rows = [
        ("Módulo", "Pmp", study.module.pmp_w, "W", "memoria / catálogo", ""),
        ("Módulo", "Vmp", study.module.vmp_v, "V", "", ""),
        ("Módulo", "Imp", study.module.imp_a, "A", "", ""),
        ("Módulo", "Voc", study.module.voc_v, "V", "", ""),
        ("Módulo", "Isc", study.module.isc_a, "A", "", ""),
        ("Módulo", "β_Voc", study.module.beta_voc_per_c, "1/°C", "memoria −0.20 %/°C (Q2)", "verify datasheet"),
        ("Módulo", "β_Vmp", study.module.beta_vmp_per_c, "1/°C", "Q2", "verify"),
        ("Módulo", "f_bif", study.module.bifacial_current_factor, "-", "estudio 1.1 (Q2)", ""),
        ("ITS", "modelo", study.station.model, "", "", ""),
        ("ITS", "I máx MPPT", study.station.imax_per_mppt_a, "A", "Q3", "verify meaning"),
        ("ITS", "entradas DC", study.station.dc_inputs_total, "", "", ""),
        ("Sitio", "T mín diseño", study.site.t_min_design_c, "°C", study.site.t_min_basis, "Q1"),
        ("Sitio", "EPSG", study.site.epsg, "", "Q12", "unconfirmed" if not study.site.epsg_confirmed else ""),
        ("Reglas", "regla de corriente", study.rules.current_rule, "", "Q8", "verify clauses"),
        ("Reglas", "factores", str(study.rules.current_factors), "", "", ""),
        ("Reglas", "ΔV máx trayecto", study.rules.vd_max_pct_path, "%", "Q7", "verify"),
        ("Reglas", "holgura", study.rules.cable_slack_pct, "%", "Q10", ""),
        ("Reglas", "cola terminación", study.rules.termination_tail_m, "m", "Q10", ""),
        ("Reglas", "partir tracker", study.rules.allow_split_tracker, "", "Q11", ""),
        ("Economía", "precio energía", study.economics.energy_price_per_mwh, "USD/MWh", "Q5", ""),
        ("Economía", "tasa descuento", study.economics.discount_rate_pct, "%", "Q5", ""),
        ("Economía", "vida", study.economics.life_years, "años", "Q5", ""),
        ("Economía", "escalación", study.economics.escalation_pct_per_year, "%", "Q5", ""),
        ("Economía", "degradación", study.economics.degradation_pct_per_year, "%", "Q5", ""),
        ("Energía", "H_eq", study.energy.heq_h, "h", "PVsyst", ""),
        ("IEC 60228", "R20", "tabla sembrada", "Ω/km", "seed", "verify"),
    ]
    for row in rows:
        su.append(list(row))
        if row[-1]:
            for col in range(1, 7):
                su.cell(su.max_row, col).fill = VERIFY_FILL
    _autosize(su, 6)

    cl = wb.create_sheet("Clausulas")
    _header(cl, 1, ["Id", "Norma", "Cláusula", "Tema", "Verificado", "Nota"])
    for c in CLAUSES:
        cl.append([c["id"], c["standard"], c["clause"], c["topic"], "sí" if c["verified"] else "verify", c["note"]])
        if not c["verified"]:
            for col in range(1, 7):
                cl.cell(cl.max_row, col).fill = VERIFY_FILL
    _autosize(cl, 6)

    pr = wb.create_sheet("Precios")
    _header(pr, 1, ["Clave", "Categoría", "Descripción", "Unidad", "Región", "Moneda", "Material", "MO", "Fecha", "Estimado", "Fuente"])
    for p in study.price_snapshot:
        pr.append(
            [
                p.key,
                p.category,
                p.description,
                p.unit,
                p.region,
                p.currency,
                p.material_per_unit,
                p.labor_per_unit,
                p.price_date,
                "ESTIMADO" if p.estimated else "",
                (p.source.file or "") + (" " + (p.source.cell or "")),
            ]
        )
        if p.estimated:
            pr.cell(pr.max_row, 10).fill = VERIFY_FILL
    _autosize(pr, 11)

    cu = wb.create_sheet("Cumplimiento")
    _header(cu, 1, ["Alternativa", "Código", "Etiqueta", "Valor", "Límite", "Unidad", "Margen %", "Severidad", "Fórmula", "Cláusula", "Verify"])
    for r in ranked:
        for c in r.compliance:
            cu.append(
                [
                    r.alternative_id,
                    c.code,
                    c.label_es,
                    c.value,
                    c.limit,
                    c.unit,
                    c.margin_pct,
                    c.severity,
                    c.formula,
                    c.clause,
                    "verify" if c.clause_verified is False else "",
                ]
            )
    _autosize(cu, 11)

    for r in ranked:
        name = f"BOM_{r.alternative_id}"[:31]
        bw = wb.create_sheet(name)
        _header(bw, 1, ["Clave", "Categoría", "Nivel", "Descripción", "Unidad", "Cantidad", "Material unitario", "MO unitario", "Total", "Estimado", "Región", "Regla"])
        for ln in r.bom:
            bw.append(
                [
                    ln.price_key,
                    ln.category,
                    ln.level,
                    ln.description,
                    ln.unit,
                    ln.quantity,
                    ln.material_unit,
                    ln.labor_unit,
                    ln.total,
                    "ESTIMADO" if ln.estimated_price else "",
                    ln.region_used,
                    ln.rule,
                ]
            )
        if r.bom:
            last = 1 + len(r.bom)
            bw.cell(last + 1, 9, f"=SUM(I2:I{last})")
        _autosize(bw, 12)

        sn = f"Segmentos_{r.alternative_id}"[:31]
        sw = wb.create_sheet(sn)
        _header(
            sw,
            1,
            [
                "Id",
                "Nivel",
                "De",
                "A",
                "L ruta m",
                "Polos",
                "Paralelo",
                "Conductor",
                "Sección mm²",
                "Instalación",
                "Strings aguas abajo",
                "R_T Ω/km",
                "T °C",
                "I_vd A",
                "ΔV V",
                "ΔV %",
                "Pérd. W",
            ],
        )
        for s in r.segments:
            sw.append(
                [
                    s.id,
                    s.level,
                    s.from_id,
                    s.to_id,
                    s.route_length_m,
                    s.poles,
                    s.parallel,
                    s.conductor,
                    s.section_mm2,
                    s.installation,
                    s.strings_downstream,
                    s.r_t_ohm_per_km,
                    s.conductor_temp_c,
                    s.i_vd_a,
                    s.dv_v,
                    s.dv_pct,
                    s.p_loss_stc_w,
                ]
            )
        _autosize(sw, 17)

    obs = wb.create_sheet("Observaciones")
    _header(obs, 1, ["Alternativa", "Código", "Severidad", "ES", "EN", "Activos", "Verify"])
    for r in ranked:
        for item in r.lint:
            obs.append(
                [
                    r.alternative_id,
                    item.code,
                    item.severity,
                    item.message_es,
                    item.message_en,
                    ",".join(item.asset_ids),
                    "verify" if item.verified is False else "",
                ]
            )
    _autosize(obs, 7)

    # Label self-check
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=1):
            for cell in row:
                val = str(cell.value or "")
                if "USD/MWp" in val:
                    raise RuntimeError("LABEL_UNIT: header contains USD/MWp")

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def study_xlsx_filename(block_name: str) -> str:
    safe = block_name.replace(" ", "_")
    return f"Estudio_DC_{safe}_{date.today().isoformat()}.xlsx"


def price_library_workbook(lib) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Precios"
    cols = [
        "key",
        "category",
        "description",
        "unit",
        "region",
        "currency",
        "material_per_unit",
        "labor_per_unit",
        "price_date",
        "estimated",
        "source_file",
        "source_cell",
        "note",
    ]
    _header(ws, 1, cols)
    for p in lib.items:
        ws.append(
            [
                p.key,
                p.category,
                p.description,
                p.unit,
                p.region,
                p.currency,
                p.material_per_unit,
                p.labor_per_unit,
                p.price_date,
                p.estimated,
                p.source.file if p.source else "",
                p.source.cell if p.source else "",
                p.source.note if p.source else "",
            ]
        )
    _autosize(ws, len(cols))
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def parse_price_library_xlsx(data: bytes) -> list[PriceItem]:
    from openpyxl import load_workbook
    from app.dc_study.models import PriceItem, Provenance

    wb = load_workbook(io.BytesIO(data), data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(c or "").strip() for c in rows[0]]
    idx = {h: i for i, h in enumerate(header)}
    items: list[PriceItem] = []
    for row in rows[1:]:
        if not row or not row[idx.get("key", 0)]:
            continue

        def g(name, default=None):
            i = idx.get(name)
            if i is None or i >= len(row):
                return default
            return row[i]

        items.append(
            PriceItem(
                key=str(g("key")),
                category=g("category") or "other",
                description=str(g("description") or ""),
                unit=str(g("unit") or "m"),
                region=g("region") or "MX",
                currency=str(g("currency") or "USD"),
                material_per_unit=float(g("material_per_unit") or 0),
                labor_per_unit=float(g("labor_per_unit") or 0),
                price_date=str(g("price_date")) if g("price_date") else None,
                estimated=bool(g("estimated")),
                source=Provenance(
                    source="user",
                    file=str(g("source_file") or "") or None,
                    cell=str(g("source_cell") or "") or None,
                    note=str(g("note") or "") or None,
                ),
            )
        )
    return items
