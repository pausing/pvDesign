"""Seed templates, study factory, aggregate lengths from the Mendizábal study."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from app.dc_study.models import (
    Alternative,
    AlternativeTemplate,
    BoxType,
    CableType,
    DcStudy,
    DesignRules,
    Economics,
    EnergyProfile,
    InverterStationElectrical,
    ModuleElectrical,
    Segment,
    SiteConditions,
    TminCandidate,
    Provenance,
)
from app.models import ItsAssetSpec, ItsPvBlock

SEED_DIR = Path(__file__).resolve().parent / "seed"
FIXTURE_PARAMS = (
    Path(__file__).resolve().parents[2] / "tests" / "dc_study" / "fixtures" / "mendizabal" / "parameters.json"
)

# Aggregate one-way metres from parameters.json study_alternatives (manual_table).
# Lengths are study totals (both poles already in the study text as "m"); we treat
# them as one-way route metres as written in the memoria quantity rows.
STUDY_AGGREGATES: dict[str, list[dict]] = {
    "OP1": [
        {"level": "N1", "conductor": "Cu", "section_mm2": 8, "route_length_m": 68218, "installation": "aerial_messenger", "strings_downstream": 16},
        {"level": "N2", "conductor": "Cu", "section_mm2": 400, "route_length_m": 12482.6, "installation": "buried_direct", "strings_downstream": 16, "worst_run": True},
    ],
    "OP2.1": [
        {"level": "N1", "conductor": "Cu", "section_mm2": 8, "route_length_m": 143398, "installation": "aerial_messenger", "strings_downstream": 16},
        {"level": "N2", "conductor": "Cu", "section_mm2": 500, "route_length_m": 33010, "installation": "aerial_messenger", "strings_downstream": 16, "worst_run": True},
    ],
    "OP2.1a": [
        {"level": "N1", "conductor": "Cu", "section_mm2": 10, "route_length_m": 131954, "installation": "aerial_messenger", "strings_downstream": 16},
        {"level": "N2", "conductor": "Al", "section_mm2": 240, "route_length_m": 27036, "installation": "aerial_messenger", "strings_downstream": 16, "worst_run": True},
        {"level": "N3", "conductor": "Al", "section_mm2": 500, "route_length_m": 8464, "installation": "buried_direct", "strings_downstream": 16},
    ],
    "OP2.2": [
        {"level": "N1", "conductor": "Al", "section_mm2": 10, "route_length_m": 143398, "installation": "aerial_messenger", "strings_downstream": 16},
        {"level": "N2", "conductor": "Al", "section_mm2": 500, "route_length_m": 33010, "installation": "aerial_messenger", "strings_downstream": 16, "worst_run": True},
    ],
    "OP2.2a": [
        {"level": "N1", "conductor": "Al", "section_mm2": 10, "route_length_m": 66027.6, "installation": "aerial_messenger", "strings_downstream": 12},
        {"level": "N2", "conductor": "Al", "section_mm2": 500, "route_length_m": 41584.5, "installation": "aerial_messenger", "strings_downstream": 12, "worst_run": True},
        {"level": "N3", "conductor": "Al", "section_mm2": 500, "route_length_m": 9328.3, "installation": "buried_direct", "strings_downstream": 12},
    ],
    "OP3.1": [
        {"level": "N0", "conductor": "Cu", "section_mm2": 4, "route_length_m": 0, "installation": "clip_on_tracker", "strings_downstream": 1},
        {"level": "N1", "conductor": "Al", "section_mm2": 95, "route_length_m": 126680, "installation": "aerial_messenger", "strings_downstream": 16},
        {"level": "N3", "conductor": "Al", "section_mm2": 500, "route_length_m": 5932, "installation": "buried_direct", "strings_downstream": 16, "worst_run": True},
    ],
    "OP3.1a": [
        {"level": "N1", "conductor": "Al", "section_mm2": 500, "route_length_m": 60810.2, "installation": "aerial_messenger", "strings_downstream": 12},
        {"level": "N3", "conductor": "Al", "section_mm2": 500, "route_length_m": 9424.6, "installation": "buried_direct", "strings_downstream": 12, "worst_run": True},
    ],
    "OP3.2": [
        {"level": "N1", "conductor": "Cu", "section_mm2": 50, "route_length_m": 126680, "installation": "aerial_messenger", "strings_downstream": 16},
        {"level": "N3", "conductor": "Cu", "section_mm2": 500, "route_length_m": 5932, "installation": "buried_direct", "strings_downstream": 16, "worst_run": True},
    ],
}

STUDY_BOXES = {
    "OP1": 40,
    "OP2.1": 40,
    "OP2.1a": 51,
    "OP2.2": 40,
    "OP2.2a": 50,
    "OP3.1": 40,
    "OP3.1a": 51,
    "OP3.2": 40,
    "OPT_DXF": 40,
}

STUDY_STRINGS = {
    "OP1": 592,
    "OP2.1": 592,
    "OP2.1a": 592,
    "OP2.2": 592,
    "OP2.2a": 586,
    "OP3.1": 592,
    "OP3.1a": 592,
    "OP3.2": 592,
}


@lru_cache(maxsize=1)
def _templates_file() -> dict:
    return json.loads((SEED_DIR / "alternative_templates.json").read_text(encoding="utf-8"))


def alternative_templates() -> list[AlternativeTemplate]:
    return [AlternativeTemplate.model_validate(t) for t in _templates_file()["templates"]]


def seed_box_types() -> list[BoxType]:
    return [BoxType.model_validate(b) for b in _templates_file()["box_types"]]


def template_by_id(tid: str) -> Optional[AlternativeTemplate]:
    return next((t for t in alternative_templates() if t.id == tid), None)


@lru_cache(maxsize=1)
def parameters() -> dict:
    if FIXTURE_PARAMS.exists():
        return json.loads(FIXTURE_PARAMS.read_text(encoding="utf-8"))
    return {}


def study_reference_cost(template_id: str) -> Optional[float]:
    for row in parameters().get("study_alternatives", []):
        if row.get("id") == template_id:
            return row.get("cost_usd_row8")
    return None


def aggregate_segments(template_id: str) -> list[Segment]:
    rows = STUDY_AGGREGATES.get(template_id, [])
    segs: list[Segment] = []
    for i, row in enumerate(rows):
        segs.append(
            Segment(
                id=f"{template_id}-agg-{i}",
                level=row["level"],
                from_id="aggregate",
                to_id="aggregate",
                route_length_m=row["route_length_m"],
                poles=2,
                parallel=1,
                conductor=row["conductor"],
                section_mm2=row["section_mm2"],
                installation=row["installation"],
                strings_downstream=row["strings_downstream"],
                aggregate=True,
                worst_run=bool(row.get("worst_run")),
            )
        )
    return segs


def alternative_from_template(template_id: str, name: Optional[str] = None, length_source: Optional[str] = None) -> Alternative:
    tmpl = template_by_id(template_id)
    if tmpl is None:
        raise ValueError(f"Unknown template {template_id}")
    src = length_source or ("geometry" if template_id == "OPT_DXF" else "manual_table")
    segs = aggregate_segments(template_id) if src == "manual_table" else []
    slug = (name or tmpl.id).replace(".", "_")
    return Alternative(
        id=tmpl.id,
        template_id=tmpl.id,
        name=slug,
        length_source=src,  # type: ignore[arg-type]
        manual_segments=segs,
        declared_boxes=STUDY_BOXES.get(tmpl.id),
        declared_strings=STUDY_STRINGS.get(tmpl.id),
    )


def default_cable_types() -> list[CableType]:
    seed_path = Path(__file__).resolve().parent / "seed" / "dc_study_seed.json"
    if not seed_path.exists():
        seed_path = (
            Path(__file__).resolve().parents[2]
            / "tests"
            / "dc_study"
            / "fixtures"
            / "mendizabal"
            / "dc_study_seed.json"
        )
    if seed_path.exists():
        data = json.loads(seed_path.read_text(encoding="utf-8"))
        return [CableType.model_validate(c) for c in data.get("cable_types", [])]
    return []


def module_from_spec(spec: Optional[ItsAssetSpec]) -> ModuleElectrical:
    if spec is None:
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
    return ModuleElectrical(
        spec_id=spec.id,
        pmp_w=spec.pmp_w or 655,
        vmp_v=spec.vmp_v or 41.08,
        imp_a=spec.imp_a or 15.94,
        voc_v=spec.voc_v or 49.82,
        isc_a=spec.isc_a or 16.62,
        alpha_isc_per_c=0.0005,
        beta_voc_per_c=-0.002,
        max_system_voltage_v=spec.max_voltage_v or 1500,
        bifacial=bool(spec.bifacial) if spec.bifacial is not None else True,
        bifacial_current_factor=1.1,
    )


def init_study(block: ItsPvBlock, *, price_library_id: str = "men-costos-ref", region: str = "MX", template_ids: Optional[list[str]] = None) -> DcStudy:
    module_spec = next((s for s in block.catalog if s.kind == "module"), None)
    templates = alternative_templates()
    ids = template_ids or [t.id for t in templates]
    alts = [alternative_from_template(i) for i in ids if template_by_id(i)]
    seed_path = Path(__file__).resolve().parent / "seed" / "dc_study_seed.json"
    if not seed_path.exists():
        seed_path = (
            Path(__file__).resolve().parents[2]
            / "tests"
            / "dc_study"
            / "fixtures"
            / "mendizabal"
            / "dc_study_seed.json"
        )
    if seed_path.exists():
        raw = json.loads(seed_path.read_text(encoding="utf-8"))
        study = DcStudy.model_validate({**raw, "price_library_id": price_library_id, "region": region})
        study.alternatives = alts
        study.name = f"{block.name} – estudio DC"
        return study
    return DcStudy(
        name=f"{block.name} – estudio DC",
        price_library_id=price_library_id,
        region=region,  # type: ignore[arg-type]
        module=module_from_spec(module_spec),
        station=InverterStationElectrical(),
        box_types=seed_box_types(),
        cable_types=default_cable_types(),
        site=SiteConditions(
            t_min_candidates=[
                TminCandidate(basis="tmy_min", value_c=-1.8, provenance=Provenance(source="pvsyst")),
                TminCandidate(basis="average_min", value_c=2.21, provenance=Provenance(source="study_file")),
            ]
        ),
        rules=DesignRules(),
        economics=Economics(),
        energy=EnergyProfile(),
        alternatives=alts,
    )


def ascii_ok(text: str) -> bool:
    return all(ord(ch) < 128 for ch in text)
