"""Lint catalogue (SPEC §11)."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from app.dc_study.conductors import is_standard_section, table_verified
from app.dc_study.energy import detect_pvsyst_inconsistencies
from app.dc_study.factory import template_by_id
from app.dc_study.models import Alternative, BomLine, DcStudy, LintItem, SegmentResult
from app.its_design import items_of, parent_of_map, prepare_block
from app.models import ItsPvBlock


def _lint(
    code: str,
    severity: str,
    es: str,
    en: str,
    *,
    asset_ids: Optional[list[str]] = None,
    fix_hint: Optional[str] = None,
    auto_fixable: bool = False,
    verified: Optional[bool] = None,
) -> LintItem:
    return LintItem(
        code=code,
        severity=severity,  # type: ignore[arg-type]
        message_es=es,
        message_en=en,
        asset_ids=asset_ids or [],
        fix_hint=fix_hint,
        auto_fixable=auto_fixable,
        verified=verified,
    )


def non_ascii_names(project_name: Optional[str], block: Optional[ItsPvBlock], study: DcStudy, alt: Optional[Alternative]) -> list[LintItem]:
    items: list[LintItem] = []
    names: list[tuple[str, str]] = []
    if project_name:
        names.append(("project", project_name))
    if block:
        names.append(("block", block.name))
        for it in block.items:
            names.append((it.id, it.name))
    names.append(("study", study.name))
    if alt:
        names.append((alt.id, alt.name))
    for aid, name in names:
        if any(ord(ch) >= 128 for ch in name):
            items.append(
                _lint(
                    "NON_ASCII_NAME",
                    "warn",
                    f"Nombre no ASCII: {name}",
                    f"Non-ASCII name: {name}",
                    asset_ids=[aid],
                    fix_hint="Transliterar a ASCII (Ó→O).",
                    auto_fixable=True,
                )
            )
            break
    return items


def orphan_strings(block: ItsPvBlock) -> list[LintItem]:
    working = prepare_block(block)
    parent_of = parent_of_map(working)
    boxes = {i.id for i in items_of(working, "string_box")}
    orphans: list[str] = []
    tracker_names: list[str] = []
    for s in working.strings:
        cursor = parent_of.get(s.id)
        found = False
        seen: set[str] = set()
        while cursor and cursor not in seen:
            seen.add(cursor)
            if cursor in boxes:
                found = True
                break
            cursor = parent_of.get(cursor)
        if not found:
            orphans.append(s.id)
            if s.table_id:
                tracker_names.append(s.table_id)
    if not orphans:
        return []
    unique_trackers = sorted(set(tracker_names))
    return [
        _lint(
            "ORPHAN_STRINGS",
            "fail",
            f"{len(orphans)} strings huérfanas ({', '.join(unique_trackers[:8])}).",
            f"{len(orphans)} orphan strings ({', '.join(unique_trackers[:8])}).",
            asset_ids=orphans,
            fix_hint="Asignar huérfanos a la caja más cercana con capacidad.",
            auto_fixable=True,
        )
    ]


def duplicate_boxes(block: ItsPvBlock) -> list[LintItem]:
    by_name: dict[str, list[str]] = defaultdict(list)
    coords: list[tuple[str, float, float, str]] = []
    for item in block.items:
        if item.kind not in {"string_box", "sectioning_box"}:
            continue
        by_name[item.name].append(item.id)
        coords.append((item.id, item.x, item.y, item.kind))
    dups: list[str] = []
    for name, ids in by_name.items():
        if name and len(ids) > 1:
            dups.extend(ids[1:])
    for i, (id_a, xa, ya, ka) in enumerate(coords):
        for id_b, xb, yb, kb in coords[i + 1 :]:
            if ka == kb and ((xa - xb) ** 2 + (ya - yb) ** 2) ** 0.5 <= 0.5:
                dups.append(id_b)
    dups = sorted(set(dups))
    if not dups:
        return []
    return [
        _lint(
            "DUPLICATE_BOX",
            "fail",
            f"{len(dups)} cajas duplicadas.",
            f"{len(dups)} duplicate boxes.",
            asset_ids=dups,
            fix_hint="Eliminar el duplicado posterior y reasignar hijos.",
            auto_fixable=True,
        )
    ]


def lint_study(
    study: DcStudy,
    alternative: Optional[Alternative],
    block: Optional[ItsPvBlock],
    segments: Optional[list[SegmentResult]] = None,
    bom: Optional[list[BomLine]] = None,
    project_name: Optional[str] = None,
) -> list[LintItem]:
    out: list[LintItem] = []
    if block is not None:
        out.extend(orphan_strings(block))
        out.extend(duplicate_boxes(block))
        if not study.site.epsg_confirmed:
            out.append(
                _lint(
                    "EPSG_UNCONFIRMED",
                    "info",
                    f"EPSG {study.site.epsg} no confirmado (pregunta abierta Q12).",
                    f"EPSG {study.site.epsg} unconfirmed (open question Q12).",
                )
            )
    out.extend(non_ascii_names(project_name, block, study, alternative))

    if study.site.t_min_basis == "average_min":
        out.append(
            _lint(
                "TMIN_NOT_EXTREME",
                "warn",
                "T mín de diseño es un promedio, no un extremo.",
                "Design T_min is an average, not an extreme.",
                fix_hint="Elegir récord, ASHRAE extrema o TMY mín.",
            )
        )
    elif study.site.t_min_basis == "tmy_min":
        out.append(
            _lint(
                "TMIN_NOT_EXTREME",
                "info",
                "T mín tomada del TMY: no es un extremo de récord.",
                "T_min from TMY: not a record extreme.",
            )
        )

    if study.module.beta_vmp_per_c is None and study.module.gamma_pmp_per_c is not None:
        out.append(
            _lint(
                "MODULE_VMP_COEF_PROXY",
                "warn",
                "β_Vmp ausente; se usa γ_Pmp como aproximación.",
                "β_Vmp missing; using γ_Pmp as proxy.",
            )
        )
    if study.module.beta_vmp_per_c is None and study.module.gamma_pmp_per_c is None:
        out.append(
            _lint(
                "MODULE_VMP_COEF_PROXY",
                "fail",
                "Faltan β_Vmp y γ_Pmp.",
                "Both β_Vmp and γ_Pmp are missing.",
            )
        )
    if study.site.t_cell_max_c is None and not (study.energy.pvsyst and study.energy.pvsyst.t_array_max_c):
        if study.site.delta_t_cell_c is None:
            out.append(
                _lint(
                    "TCELL_MISSING",
                    "fail",
                    "T célula máxima no definida.",
                    "Max cell temperature is not defined.",
                )
            )

    if study.energy.pvsyst:
        notes = list(study.energy.pvsyst.inconsistencies or [])
        if not notes and study.energy.pvsyst.variant:
            notes = detect_pvsyst_inconsistencies(
                study.energy.pvsyst.variant,
                study.module.pmp_w,
                0.0,
                None,
            )
        if notes:
            out.append(
                _lint(
                    "PVSYST_INCONSISTENT",
                    "warn",
                    "PVsyst no coincide con el estudio: " + "; ".join(notes),
                    "PVsyst inconsistent with study: " + "; ".join(notes),
                )
            )

    if not table_verified():
        out.append(
            _lint(
                "CABLE_NONSTANDARD_SECTION",
                "info",
                "Tabla IEC 60228 R20 marcada verify — no usar como verdad legal.",
                "IEC 60228 R20 table flagged verify — not a legal source of truth.",
                verified=False,
            )
        )

    if alternative:
        tmpl = template_by_id(alternative.template_id)
        n_boxes = alternative.declared_boxes
        inputs = study.station.dc_inputs_total
        mode = (alternative.overrides or {}).get("paralleling_mode")
        if not mode:
            mode = tmpl.paralleling.mode if tmpl and tmpl.paralleling else "none"
        allow = study.rules.allow_parallel_feeders_per_input or mode in {"sb_merge", "y_connector"}
        if n_boxes is not None and n_boxes > inputs and not allow:
            out.append(
                _lint(
                    "BOXES_GT_INPUTS",
                    "fail",
                    f"{n_boxes} cajas vs {inputs} entradas DC sin paralelo declarado.",
                    f"{n_boxes} boxes vs {inputs} DC inputs with no paralleling.",
                    fix_hint="Usar plantilla sb_merge o permitir paralelo.",
                )
            )
        block_n = len(block.strings) if block else None
        alt_n = alternative.declared_strings
        if block_n and alt_n and alt_n != block_n:
            out.append(
                _lint(
                    "STRING_COUNT_MISMATCH",
                    "warn",
                    f"Strings de la alternativa ({alt_n}) ≠ bloque ({block_n}).",
                    f"Alternative strings ({alt_n}) ≠ block ({block_n}).",
                )
            )
        p_string = study.module.pmp_w * 28 / 1000.0
        if alt_n:
            pass
        # Non-integer strings if declared dc doesn't divide
        if segments:
            for seg in segments:
                if not is_standard_section(seg.conductor, seg.section_mm2):
                    out.append(
                        _lint(
                            "CABLE_NONSTANDARD_SECTION",
                            "warn",
                            f"Sección {seg.conductor} {seg.section_mm2} mm² no está en IEC 60228 (verify) para esa clase.",
                            f"Section {seg.conductor} {seg.section_mm2} mm² not in IEC 60228 seed table.",
                            verified=False,
                        )
                    )
                    break
        if any(c.ampacity is None for c in study.cable_types):
            out.append(
                _lint(
                    "AMPACITY_MISSING",
                    "warn",
                    "Sin tablas de ampacidad importadas (pregunta abierta Q9). Comprobación omitida.",
                    "No ampacity tables imported (open question Q9). Check skipped.",
                )
            )

    estimated = [p for p in study.price_snapshot if p.estimated]
    if estimated:
        out.append(
            _lint(
                "PRICE_ESTIMATED",
                "warn",
                f"{len(estimated)} precios ESTIMADOS en la biblioteca.",
                f"{len(estimated)} ESTIMATED prices in the library.",
            )
        )
    if study.price_snapshot and all(p.price_date is None for p in study.price_snapshot):
        out.append(
            _lint(
                "PRICE_UNDATED",
                "info",
                "Precios sin fecha (pregunta abierta Q6).",
                "Prices have no date (open question Q6).",
            )
        )

    # Dedup
    uniq: list[LintItem] = []
    seen: set[str] = set()
    for item in out:
        k = f"{item.code}:{item.message_en}"
        if k in seen:
            continue
        seen.add(k)
        uniq.append(item)
    return uniq


def non_integer_strings(dc_mwp: float, string_kwp: float) -> Optional[LintItem]:
    n = dc_mwp * 1000.0 / string_kwp
    if abs(n - round(n)) > 0.05:
        return _lint(
            "NON_INTEGER_STRINGS",
            "fail",
            f"Potencia DC / string no entera ({n:.1f} strings).",
            f"DC power / string power is not an integer ({n:.1f} strings).",
        )
    return None
