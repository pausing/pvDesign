from __future__ import annotations

from copy import deepcopy
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.dc_study.economics import economics_complete, econ_missing_lint
from app.dc_study.energy import detect_pvsyst_inconsistencies, parse_pvsyst_bytes
from app.dc_study.engine import block_kpis, evaluate_study, n_modules_per_string, s_rated_kva
from app.dc_study.export_xlsx import build_study_workbook, study_xlsx_filename
from app.dc_study.factory import alternative_from_template, alternative_templates, ascii_ok, init_study
from app.dc_study.lint import lint_study, non_integer_strings, orphan_strings
from app.dc_study.models import (
    Alternative,
    AlternativeCreate,
    DcStudy,
    DcStudyFixRequest,
    DcStudyInitRequest,
    DcStudyRunRequest,
    Segment,
)
from app.dc_study.price_store import get_library, seed_default_library, snapshot_items
from app.http_files import attachment_headers
from app.dc_study.fixes import assign_orphan_strings
from app.its_design import find_block, prepare_block, replace_block
from app.models import ItsDesign, ItsPvBlock, Project
from app import storage

router = APIRouter(prefix="/api/projects", tags=["dc-study"])


def _require_project(project_id: str) -> Project:
    project = storage.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _require_block(project: Project, block_id: str) -> ItsPvBlock:
    block = find_block(project.its_design, block_id)
    if block is None:
        raise HTTPException(status_code=404, detail="ITS block not found")
    return prepare_block(block)


def _save_block(project: Project, block: ItsPvBlock) -> ItsPvBlock:
    project.its_design = replace_block(project.its_design, block)
    saved = storage.save_project(project)
    found = find_block(saved.its_design, block.id)
    assert found is not None
    return found


def _attach_prices(study: DcStudy) -> DcStudy:
    seed_default_library()
    if not study.price_snapshot:
        study = study.model_copy(update={"price_snapshot": snapshot_items(study.price_library_id)})
    return study


@router.get("/{project_id}/its-design/blocks/{block_id}/dc-study")
def get_dc_study(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    return block.dc_study


@router.put("/{project_id}/its-design/blocks/{block_id}/dc-study")
def put_dc_study(project_id: str, block_id: str, body: DcStudy):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    block = block.model_copy(update={"dc_study": body})
    saved = _save_block(project, block)
    return saved.dc_study


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/init")
def init_dc_study(project_id: str, block_id: str, body: DcStudyInitRequest | None = None):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    body = body or DcStudyInitRequest()
    study = init_study(
        block,
        price_library_id=body.price_library_id or "men-costos-ref",
        region=body.region or "MX",
        template_ids=body.template_ids,
    )
    study = _attach_prices(study)
    block = block.model_copy(update={"dc_study": study})
    saved = _save_block(project, block)
    return saved.dc_study


@router.get("/{project_id}/its-design/blocks/{block_id}/dc-study/templates")
def list_templates(project_id: str, block_id: str):
    _require_block(_require_project(project_id), block_id)
    return alternative_templates()


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/lint")
def post_lint(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study on this block")
    items = lint_study(study, None, block, project_name=project.name)
    for alt in study.alternatives:
        items.extend(lint_study(study, alt, block, project_name=project.name))
    uniq = []
    seen = set()
    for it in items:
        k = f"{it.code}:{it.message_en}"
        if k in seen:
            continue
        seen.add(k)
        uniq.append(it)
    return uniq


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/fix")
def post_fix(project_id: str, block_id: str, body: DcStudyFixRequest):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if body.code == "ORPHAN_STRINGS":
        block = assign_orphan_strings(block)
    elif body.code == "DUPLICATE_BOX":
        keep: set[str] = set()
        drop: set[str] = set()
        seen_name: dict[str, str] = {}
        for item in block.items:
            if item.kind not in {"string_box", "sectioning_box"}:
                continue
            if item.name in seen_name:
                drop.add(item.id)
            else:
                seen_name[item.name] = item.id
                keep.add(item.id)
        parent_of = dict(block.assignments.parent_of)
        for child, parent in list(parent_of.items()):
            if parent in drop:
                # re-point to kept namesake if any
                item = next((i for i in block.items if i.id == parent), None)
                if item and item.name in seen_name:
                    parent_of[child] = seen_name[item.name]
                else:
                    parent_of.pop(child, None)
        items = [i for i in block.items if i.id not in drop]
        block = block.model_copy(update={"items": items, "assignments": block.assignments.model_copy(update={"parent_of": parent_of})})
    elif body.code == "NON_ASCII_NAME":
        from app.http_files import ascii_fallback_filename

        block = block.model_copy(update={"name": ascii_fallback_filename(block.name, default="bloque")})
        if study:
            study = study.model_copy(update={"name": ascii_fallback_filename(study.name, default="estudio")})
            alts = [a.model_copy(update={"name": ascii_fallback_filename(a.name, default=a.id)}) for a in study.alternatives]
            study = study.model_copy(update={"alternatives": alts})
            block = block.model_copy(update={"dc_study": study})
    else:
        raise HTTPException(status_code=400, detail=f"No auto-fix for {body.code}")
    saved = _save_block(project, block)
    lint = lint_study(saved.dc_study, None, saved, project_name=project.name) if saved.dc_study else []
    return {"block": saved, "lint": lint}


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/energy/pvsyst")
async def upload_pvsyst(project_id: str, block_id: str, file: UploadFile = File(...)):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study on this block")
    data = await file.read()
    profile = parse_pvsyst_bytes(data, file.filename or "pvsyst.csv")
    if profile.pvsyst:
        notes = detect_pvsyst_inconsistencies(profile.pvsyst.variant, study.module.pmp_w, 0.0, None)
        if not notes and profile.pvsyst.inconsistencies:
            notes = profile.pvsyst.inconsistencies
        profile = profile.model_copy(update={"pvsyst": profile.pvsyst.model_copy(update={"inconsistencies": notes})})
    study = study.model_copy(update={"energy": profile})
    block = block.model_copy(update={"dc_study": study})
    saved = _save_block(project, block)
    return saved.dc_study.energy if saved.dc_study else profile


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/alternatives")
def add_alternative(project_id: str, block_id: str, body: AlternativeCreate):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study on this block")
    alt = alternative_from_template(body.template_id, body.name, body.length_source)
    if any(a.id == alt.id for a in study.alternatives):
        alt = alt.model_copy(update={"id": f"{alt.id}-{uuid4().hex[:6]}"})
    study = study.model_copy(update={"alternatives": study.alternatives + [alt]})
    block = block.model_copy(update={"dc_study": study})
    _save_block(project, block)
    return alt


@router.patch("/{project_id}/its-design/blocks/{block_id}/dc-study/alternatives/{aid}")
def patch_alternative(project_id: str, block_id: str, aid: str, body: Alternative):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study")
    alts = [body if a.id == aid else a for a in study.alternatives]
    if not any(a.id == aid for a in study.alternatives):
        raise HTTPException(status_code=404, detail="Alternative not found")
    study = study.model_copy(update={"alternatives": alts})
    _save_block(project, block.model_copy(update={"dc_study": study}))
    return body


@router.delete("/{project_id}/its-design/blocks/{block_id}/dc-study/alternatives/{aid}", status_code=204)
def delete_alternative(project_id: str, block_id: str, aid: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study")
    study = study.model_copy(update={"alternatives": [a for a in study.alternatives if a.id != aid]})
    _save_block(project, block.model_copy(update={"dc_study": study}))


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/alternatives/{aid}/clone")
def clone_alternative(project_id: str, block_id: str, aid: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study")
    src = next((a for a in study.alternatives if a.id == aid), None)
    if src is None:
        raise HTTPException(status_code=404, detail="Alternative not found")
    clone = src.model_copy(deep=True)
    clone.id = f"{src.id}-copy-{uuid4().hex[:4]}"
    clone.name = f"{src.name}_copy"
    clone.locked = False
    study = study.model_copy(update={"alternatives": study.alternatives + [clone]})
    _save_block(project, block.model_copy(update={"dc_study": study}))
    return clone


class ManualSegmentParse(BaseModel):
    rows: list[Segment] = []
    errors: list[str] = []


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/alternatives/{aid}/manual-segments/parse")
async def parse_manual_segments(project_id: str, block_id: str, aid: str, file: UploadFile = File(...)):
    from openpyxl import load_workbook
    import io

    data = await file.read()
    wb = load_workbook(io.BytesIO(data), data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    errors: list[str] = []
    segs: list[Segment] = []
    if not rows:
        return {"rows": [], "errors": ["empty"]}
    header = [str(c or "").strip().lower() for c in rows[0]]
    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None
    i_nivel = col("nivel", "level")
    i_de = col("de", "from")
    i_a = col("a", "to")
    i_l = col("longitud_ruta_m", "l ruta m", "route_length_m")
    i_n = col("strings_aguas_abajo", "strings")
    i_c = col("conductor")
    i_s = col("seccion_mm2", "sección_mm2", "section_mm2")
    i_i = col("instalacion", "instalación", "installation")
    for ridx, row in enumerate(rows[1:], start=2):
        try:
            nivel = str(row[i_nivel] if i_nivel is not None else "N1")
            if nivel in {"Nivel 2", "Level 2", "N2"}:
                nivel = "N2"
            segs.append(
                Segment(
                    id=f"man-{ridx}",
                    level=nivel,  # type: ignore[arg-type]
                    from_id=str(row[i_de] if i_de is not None else ""),
                    to_id=str(row[i_a] if i_a is not None else ""),
                    route_length_m=float(row[i_l] or 0),
                    strings_downstream=float(row[i_n] or 0),
                    conductor=str(row[i_c] or "Cu"),  # type: ignore[arg-type]
                    section_mm2=float(row[i_s] or 0),
                    installation=str(row[i_i] or "aerial_messenger"),  # type: ignore[arg-type]
                )
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"row {ridx}: {exc}")
    return {"rows": segs, "errors": errors}


@router.post("/{project_id}/its-design/blocks/{block_id}/dc-study/run")
def run_dc_study(project_id: str, block_id: str, body: DcStudyRunRequest | None = None):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study on this block")
    study = _attach_prices(study)
    if not economics_complete(study.economics):
        raise HTTPException(status_code=422, detail=[econ_missing_lint().model_dump()])
    body = body or DcStudyRunRequest()
    results = evaluate_study(study, block, body.alternative_ids)
    from app.seed import utc_now

    study = study.model_copy(update={"results": results, "last_run_at": utc_now(), "price_snapshot": study.price_snapshot})
    _save_block(project, block.model_copy(update={"dc_study": study}))
    return results


@router.get("/{project_id}/its-design/blocks/{block_id}/dc-study/export/xlsx")
def export_xlsx(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    study = block.dc_study
    if study is None:
        raise HTTPException(status_code=404, detail="No dc_study")
    results = study.results or []
    data = build_study_workbook(study, results, block)
    filename = study_xlsx_filename(block.name)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=attachment_headers(filename),
    )


@router.get("/{project_id}/its-design/blocks/{block_id}/dc-study/kpis")
def block_study_kpis(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    n_s = n_modules_per_string(block)
    pmp = 655.0
    if block.dc_study:
        pmp = block.dc_study.module.pmp_w
    else:
        spec = next((s for s in block.catalog if s.kind == "module" and s.pmp_w), None)
        if spec and spec.pmp_w:
            pmp = spec.pmp_w
    s_kva = s_rated_kva(block.dc_study) if block.dc_study else 8800.0
    dc_kwp, dc_ac = block_kpis(len(block.strings), n_s, pmp, s_kva)
    return {
        "strings": len(block.strings),
        "trackers": len(block.geo_trackers or []) or sum(1 for i in block.items if i.kind == "table"),
        "dc_kwp": dc_kwp,
        "dc_ac": dc_ac,
        "orphans": orphan_strings(block),
    }
