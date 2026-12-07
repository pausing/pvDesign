"""BOM quantities and price resolution (SPEC §8, §9.8)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Optional

from app.dc_study.factory import template_by_id
from app.dc_study.models import (
    Alternative,
    BomLine,
    DcStudy,
    LintItem,
    PriceItem,
    Region,
    SegmentResult,
)

_SEC_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm", re.I)


def infer_match(item: PriceItem) -> PriceItem:
    if item.match is not None:
        return item
    desc = item.description.upper()
    conductor = None
    if " CU" in f" {desc}" or desc.startswith("CU") or "CABLE SOLAR CU" in desc or "CABLE CU" in desc:
        conductor = "Cu"
    if " AL" in f" {desc}" or "CABLE SOLAR AL" in desc or "CABLE AL" in desc or "BTCC AL" in desc:
        conductor = "Al"
    sec = None
    m = _SEC_RE.search(item.description.replace("²", "2").replace("mm2", "mm"))
    if m:
        sec = float(m.group(1).replace(",", "."))
    box_inputs = None
    box_kind = None
    bm = re.search(r"(\d+)\s*IN", desc)
    if "CB" in desc or "COMBINER" in desc or "CAJA COMB" in desc:
        box_kind = "cb"
    if "C&SB" in desc or "CSB" in desc:
        box_kind = "csb"
    if re.search(r"\bSB\b", desc) and box_kind is None:
        box_kind = "sb"
    im = re.search(r"(\d+)\s*(?:STR|STRING|IN)", desc)
    if im:
        box_inputs = int(im.group(1))
    trench = None
    tm = re.search(r"(\d+)\s*(?:CIRC|CIRCUIT)", desc)
    if tm:
        trench = int(tm.group(1))
    if conductor or sec or box_kind or trench:
        from app.dc_study.models import PriceMatch

        item = item.model_copy(
            update={
                "match": PriceMatch(
                    conductor=conductor,  # type: ignore[arg-type]
                    section_mm2=sec,
                    box_inputs=box_inputs,
                    box_kind=box_kind,  # type: ignore[arg-type]
                    trench_circuits=trench,
                )
            }
        )
    return item


def _fx(study: DcStudy, currency: str) -> Optional[float]:
    if currency.upper() == (study.economics.currency or "USD").upper() or currency.upper() == "USD":
        return 1.0
    lib_fx = None
    # snapshot does not hold fx; caller should have copied library fx into study extra
    fx = getattr(study, "fx_to_usd", None)
    if isinstance(fx, dict):
        lib_fx = fx.get(currency.upper())
    return lib_fx


def resolve_price(
    study: DcStudy,
    *,
    key: Optional[str],
    category: str,
    conductor: Optional[str] = None,
    section_mm2: Optional[float] = None,
    level: Optional[str] = None,
    box_inputs: Optional[int] = None,
    box_kind: Optional[str] = None,
    overrides: Optional[dict[str, float]] = None,
) -> tuple[Optional[PriceItem], list[LintItem]]:
    lint: list[LintItem] = []
    items = [infer_match(p) for p in study.price_snapshot]
    overrides = overrides or {}
    if key and key in overrides:
        fake = PriceItem(
            key=key,
            category=category,  # type: ignore[arg-type]
            description=key,
            unit="m",
            region=study.region,
            currency=study.economics.currency,
            material_per_unit=overrides[key],
            labor_per_unit=0.0,
            estimated=False,
            source={"source": "user"},  # type: ignore[arg-type]
        )
        return fake, lint

    def score(it: PriceItem, region: str) -> int:
        s = 0
        if key and it.key == key:
            s += 50
        m = it.match
        if m:
            if conductor and m.conductor == conductor:
                s += 10
            if section_mm2 is not None and m.section_mm2 is not None and abs(m.section_mm2 - section_mm2) < 1e-9:
                s += 10
            if level and m.level == level:
                s += 5
            if box_inputs is not None and m.box_inputs == box_inputs:
                s += 8
            if box_kind and m.box_kind == box_kind:
                s += 8
        if it.category == category:
            s += 2
        if it.region == region:
            s += 20
        return s

    region_hits = [it for it in items if score(it, study.region) >= 20 and it.region == study.region]
    ranked = sorted(items, key=lambda it: score(it, study.region), reverse=True)
    pick = None
    if ranked and score(ranked[0], study.region) >= 22:
        pick = ranked[0]
    if pick is None and key:
        same_key = [it for it in items if it.key == key]
        regional = [it for it in same_key if it.region == study.region]
        pick = regional[0] if regional else (same_key[0] if same_key else None)
        if pick and pick.region != study.region:
            lint.append(
                LintItem(
                    code="PRICE_OTHER_REGION",
                    severity="warn",
                    message_es=f"Precio {pick.key} tomado de región {pick.region} (estudio {study.region}).",
                    message_en=f"Price {pick.key} taken from region {pick.region} (study {study.region}).",
                )
            )
    if pick is None:
        return None, lint
    if pick.region != study.region:
        if not any(x.code == "PRICE_OTHER_REGION" for x in lint):
            lint.append(
                LintItem(
                    code="PRICE_OTHER_REGION",
                    severity="warn",
                    message_es=f"Precio {pick.key} tomado de región {pick.region}.",
                    message_en=f"Price {pick.key} from region {pick.region}.",
                )
            )
    if pick.estimated:
        lint.append(
            LintItem(
                code="PRICE_ESTIMATED",
                severity="warn",
                message_es=f"Precio estimado: {pick.description}",
                message_en=f"Estimated price: {pick.description}",
            )
        )
    if pick.price_date is None:
        lint.append(
            LintItem(
                code="PRICE_UNDATED",
                severity="info",
                message_es=f"Precio sin fecha: {pick.description}",
                message_en=f"Undated price: {pick.description}",
            )
        )
    if pick.currency.upper() not in {study.economics.currency.upper(), "USD"}:
        fx = _fx(study, pick.currency)
        if fx is None:
            lint.append(
                LintItem(
                    code="FX_MISSING",
                    severity="fail",
                    message_es=f"Sin tipo de cambio para {pick.currency}.",
                    message_en=f"Missing FX for {pick.currency}.",
                )
            )
    return pick, lint


def cable_qty_m(length_m: float, poles: int, parallel: int, slack_pct: float, tail_m: float) -> float:
    return length_m * poles * parallel * (1.0 + slack_pct / 100.0) + 2.0 * poles * parallel * tail_m


def build_bom(
    study: DcStudy,
    alternative: Alternative,
    segments: list[SegmentResult],
    n_strings: int,
) -> tuple[list[BomLine], list[LintItem]]:
    rules = study.rules
    lint: list[LintItem] = []
    lines: list[BomLine] = []
    overrides = (alternative.overrides or {}).get("price_overrides") or {}

    if rules.cable_slack_pct == 0:
        lint.append(
            LintItem(
                code="SLACK_ZERO",
                severity="info",
                message_es="Holgura de cable = 0 %.",
                message_en="Cable slack is 0%.",
            )
        )
    if rules.n0_length_m is None:
        lint.append(
            LintItem(
                code="QTY_PARAM_MISSING",
                severity="info",
                message_es="Longitud N0 no definida (parámetro de cantidad).",
                message_en="N0 length not set (quantity parameter).",
            )
        )

    grouped: dict[tuple, list[SegmentResult]] = defaultdict(list)
    for seg in segments:
        key = (seg.level, seg.conductor, seg.section_mm2, seg.installation)
        grouped[key].append(seg)

    for (level, conductor, section, inst), segs in sorted(grouped.items()):
        qty = sum(cable_qty_m(s.route_length_m, s.poles, s.parallel, rules.cable_slack_pct, rules.termination_tail_m) for s in segs)
        price_key = f"cable.{conductor.lower()}.{int(section) if section == int(section) else section}.{level.lower()}"
        item, plint = resolve_price(
            study,
            key=None,
            category="cable",
            conductor=conductor,
            section_mm2=section,
            level=level,
            overrides=overrides,
        )
        lint.extend(plint)
        if item is None:
            lint.append(
                LintItem(
                    code="PRICE_MISSING",
                    severity="fail",
                    message_es=f"Sin precio para cable {conductor} {section} mm² {level}.",
                    message_en=f"Missing price for {conductor} {section} mm² {level}.",
                )
            )
        mat = item.material_per_unit if item else 0.0
        lab = item.labor_per_unit if item else 0.0
        lines.append(
            BomLine(
                price_key=item.key if item else price_key,
                category="cable",
                description=item.description if item else f"Cable {conductor} {section} mm² {level}",
                level=level,  # type: ignore[arg-type]
                unit="m",
                quantity=qty,
                material_unit=mat,
                labor_unit=lab,
                total=qty * (mat + lab),
                estimated_price=bool(item.estimated) if item else False,
                region_used=(item.region if item else study.region),
                rule="Σ L_ruta × polos × paralelo × (1+holgura) + 2 × polos × paralelo × cola",
            )
        )
        if any(s.aggregate for s in segs):
            lint.append(
                LintItem(
                    code="MANUAL_AGGREGATE",
                    severity="info",
                    message_es=f"Longitudes agregadas en {level}.",
                    message_en=f"Aggregate lengths at {level}.",
                )
            )

    n_boxes = alternative.declared_boxes or 0
    tmpl = template_by_id(alternative.template_id)
    box_ids = tmpl.box_types_allowed if tmpl else []
    for bid in box_ids:
        bt = next((b for b in study.box_types if b.id == bid), None)
        if bt is None:
            continue
        # Count is not split per type without geometry; put all declared boxes on the first cb-like type
        qty = 0.0
        if bt.kind in {"cb", "csb", "tb_sb"} and n_boxes:
            if bid == box_ids[0] or (bt.kind in {"cb", "csb", "tb_sb"} and bid == next(
                (x for x in box_ids if next((b for b in study.box_types if b.id == x), None)), box_ids[0]
            )):
                qty = float(n_boxes)
        if bt.kind == "sb" and n_boxes and "sb" in box_ids:
            qty = float(n_boxes) if tmpl and tmpl.archetype == "combiner" else 0.0
        if qty <= 0:
            continue
        item, plint = resolve_price(
            study,
            key=bt.price_key,
            category="box",
            box_inputs=bt.inputs,
            box_kind=bt.kind,
            overrides=overrides,
        )
        lint.extend(plint)
        mat = item.material_per_unit if item else 0.0
        lab = item.labor_per_unit if item else 0.0
        if item is None:
            lint.append(
                LintItem(
                    code="PRICE_MISSING",
                    severity="fail",
                    message_es=f"Sin precio para caja {bt.id}.",
                    message_en=f"Missing price for box {bt.id}.",
                )
            )
        lines.append(
            BomLine(
                price_key=item.key if item else bt.price_key,
                category="box",
                description=item.description if item else bt.id,
                unit="pcs",
                quantity=qty,
                material_unit=mat,
                labor_unit=lab,
                total=qty * (mat + lab),
                estimated_price=bool(item.estimated) if item else False,
                region_used=(item.region if item else study.region),
                rule="conteo por tipo de caja",
            )
        )
        break  # avoid double-counting declared box total

    if tmpl and tmpl.archetype == "harness_bus":
        item, plint = resolve_price(study, key=None, category="harness", overrides=overrides)
        lint.extend(plint)
        mat = item.material_per_unit if item else 0.0
        lab = item.labor_per_unit if item else 0.0
        lines.append(
            BomLine(
                price_key=item.key if item else "harness",
                category="harness",
                description=item.description if item else "Arnés",
                unit="pcs",
                quantity=float(n_strings),
                material_unit=mat,
                labor_unit=lab,
                total=n_strings * (mat + lab),
                estimated_price=bool(item.estimated) if item else False,
                region_used=(item.region if item else study.region),
                rule="un arnés por string",
            )
        )

    # Deduplicate lint codes+message
    uniq: list[LintItem] = []
    seen: set[str] = set()
    for item in lint:
        k = f"{item.code}:{item.message_en}"
        if k in seen:
            continue
        seen.add(k)
        uniq.append(item)
    lines.sort(key=lambda ln: (ln.category, ln.description))
    return lines, uniq
