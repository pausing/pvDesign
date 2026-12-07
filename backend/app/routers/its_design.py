from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response

from app.http_files import attachment_headers

from app.its_connections import (
    apply_parsed_connections,
    build_connection_workbook,
    connection_overlays,
    connection_rows,
    parse_connection_workbook,
)
from app.its_design import (
    HierarchyMoveError,
    add_electrical_level,
    apply_connection_table,
    apply_hierarchy,
    auto_assign_nearest,
    default_block,
    empty_block,
    find_block,
    lock_tracker_geometry,
    move_hierarchy_node,
    prepare_block,
    replace_block,
    set_electrical_levels,
    sync_strings_from_tables,
    validate_block,
)
from app.its_assets import (
    apply_asset_patch,
    apply_assets_workbook,
    build_assets_workbook,
    default_coord_space,
    list_project_assets,
    offset_assets,
    parse_assets_workbook,
)
from app.its_optimize import optimize_block
from app.its_trackers import assign_trackers, distribute_trackers
from app.models import (
    ItsAssetOffsetRequest,
    ItsAssetPatch,
    ItsAutoAssignRequest,
    ItsDistributeRequest,
    ItsBlockCreate,
    ItsBlockPatch,
    ItsConnectionApply,
    ItsDesign,
    ItsElectricalLevelsPatch,
    ItsHierarchy,
    ItsHierarchyMove,
    ItsOptimizeRequest,
    ItsPvBlock,
    Project,
)
from app import storage

router = APIRouter(prefix="/api/projects", tags=["its-design"])


def _xlsx_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=attachment_headers(filename),
    )


async def _read_xlsx(file: UploadFile) -> bytes:
    filename = file.filename or "upload.xlsx"
    if not filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Upload an .xlsx workbook.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    return data


def _require_project(project_id: str) -> Project:
    project = storage.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.its_design is None:
        project.its_design = ItsDesign()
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


@router.get("/{project_id}/its-design")
def get_its_design(project_id: str):
    project = _require_project(project_id)
    return project.its_design


@router.put("/{project_id}/its-design")
def put_its_design(project_id: str, body: ItsDesign):
    project = _require_project(project_id)
    synced_blocks = [sync_strings_from_tables(block) for block in body.blocks]
    project.its_design = ItsDesign(blocks=synced_blocks)
    saved = storage.save_project(project)
    return saved.its_design


@router.post("/{project_id}/its-design/blocks", status_code=201)
def create_its_block(project_id: str, body: ItsBlockCreate):
    project = _require_project(project_id)
    name = body.name.strip() or "PV block"
    if body.seed:
        block = default_block(name=name, notes=body.notes)
        block.id = str(uuid4())
    else:
        block = empty_block(str(uuid4()), name, body.notes)
    return _save_block(project, block)


@router.get("/{project_id}/its-design/blocks/{block_id}")
def get_its_block(project_id: str, block_id: str):
    project = _require_project(project_id)
    return _require_block(project, block_id)


@router.patch("/{project_id}/its-design/blocks/{block_id}")
def patch_its_block(project_id: str, block_id: str, body: ItsBlockPatch):
    project = _require_project(project_id)
    existing = _require_block(project, block_id)
    data = existing.model_dump()
    data.update(body.model_dump(exclude_unset=True))
    block = ItsPvBlock.model_validate(data)
    if body.hierarchy is not None:
        block = apply_hierarchy(block, body.hierarchy)
    else:
        block = sync_strings_from_tables(block)
    return _save_block(project, block)


@router.delete("/{project_id}/its-design/blocks/{block_id}", status_code=204)
def delete_its_block(project_id: str, block_id: str):
    project = _require_project(project_id)
    _require_block(project, block_id)
    project.its_design = ItsDesign(
        blocks=[block for block in project.its_design.blocks if block.id != block_id]
    )
    storage.save_project(project)


@router.post("/{project_id}/its-design/blocks/{block_id}/apply-hierarchy")
def apply_its_hierarchy(project_id: str, block_id: str, body: ItsHierarchy):
    project = _require_project(project_id)
    block = apply_hierarchy(_require_block(project, block_id), body)
    applied = _save_block(project, block)
    return {"block": applied, "validation": validate_block(applied)}


@router.post("/{project_id}/its-design/blocks/{block_id}/move-hierarchy")
def move_its_hierarchy(project_id: str, block_id: str, body: ItsHierarchyMove):
    project = _require_project(project_id)
    try:
        block = move_hierarchy_node(_require_block(project, block_id), body)
    except HierarchyMoveError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    moved = _save_block(project, block)
    return {"block": moved, "validation": validate_block(moved)}


@router.put("/{project_id}/its-design/blocks/{block_id}/electrical-levels")
def put_electrical_levels(project_id: str, block_id: str, body: ItsElectricalLevelsPatch):
    project = _require_project(project_id)
    try:
        block = set_electrical_levels(_require_block(project, block_id), body.electrical_levels)
    except HierarchyMoveError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    saved = _save_block(project, block)
    return {"block": saved, "validation": validate_block(saved)}


@router.post("/{project_id}/its-design/blocks/{block_id}/electrical-levels")
def create_electrical_level(
    project_id: str,
    block_id: str,
    label: str = Query(default="Custom level"),
    after_id: str | None = Query(default=None),
):
    project = _require_project(project_id)
    block = add_electrical_level(_require_block(project, block_id), label, after_id)
    saved = _save_block(project, block)
    return {"block": saved, "validation": validate_block(saved)}


@router.post("/{project_id}/its-design/blocks/{block_id}/sync-strings")
def sync_its_strings(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = sync_strings_from_tables(_require_block(project, block_id))
    synced = _save_block(project, block)
    return {"block": synced, "validation": validate_block(synced)}


@router.get("/{project_id}/its-design/blocks/{block_id}/validate")
def validate_its_block(project_id: str, block_id: str):
    project = _require_project(project_id)
    return validate_block(_require_block(project, block_id))


@router.get("/{project_id}/its-design/blocks/{block_id}/connections")
def get_connections(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    return {
        "rows": connection_rows(block),
        "overlays": connection_overlays(block),
        "validation": validate_block(block),
        "cable_metric": "manhattan",
    }


@router.post("/{project_id}/its-design/blocks/{block_id}/connections")
def post_connections(project_id: str, block_id: str, body: ItsConnectionApply):
    project = _require_project(project_id)
    block = apply_connection_table(
        _require_block(project, block_id),
        body.parent_of,
        mode=body.mode,
        capacities=body.capacities,
    )
    saved = _save_block(project, block)
    return {"block": saved, "validation": validate_block(saved)}


@router.get("/{project_id}/its-design/blocks/{block_id}/connections/template")
def download_connection_template(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    return _xlsx_response(build_connection_workbook(block, filled=False), "its_connections_template.xlsx")


@router.get("/{project_id}/its-design/blocks/{block_id}/connections/export")
def export_connections(project_id: str, block_id: str):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    return _xlsx_response(build_connection_workbook(block, filled=True), "its_connections.xlsx")


@router.post("/{project_id}/its-design/blocks/{block_id}/connections/parse")
async def parse_connections(project_id: str, block_id: str, file: UploadFile = File(...)):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    data = await _read_xlsx(file)
    try:
        parsed = parse_connection_workbook(data, block)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return parsed


@router.post("/{project_id}/its-design/blocks/{block_id}/connections/import")
async def import_connections(
    project_id: str,
    block_id: str,
    file: UploadFile = File(...),
    mode: str = Query(default="replace"),
):
    if mode not in ("replace", "merge"):
        raise HTTPException(status_code=400, detail="mode must be replace or merge")
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    data = await _read_xlsx(file)
    try:
        parsed = parse_connection_workbook(data, block)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if parsed["preview"]["errors"]:
        return {"applied": False, "preview": parsed["preview"], "block": block}
    saved = _save_block(project, apply_parsed_connections(block, parsed, mode))
    return {
        "applied": True,
        "mode": mode,
        "preview": parsed["preview"],
        "block": saved,
        "validation": validate_block(saved),
    }


@router.post("/{project_id}/its-design/blocks/{block_id}/connections/distribute")
def distribute_connections(project_id: str, block_id: str, body: ItsDistributeRequest | None = None):
    project = _require_project(project_id)
    request = body or ItsDistributeRequest()
    original = _require_block(project, block_id)
    block, report = distribute_trackers(
        original,
        mode=request.mode,
        scope=request.scope,
        tracker_ids=request.tracker_ids,
        field_id=request.field_id,
        target=request.target,
        cb_ids=request.cb_ids,
    )
    block = lock_tracker_geometry(original, block)
    saved = _save_block(project, block) if request.apply else block
    return {
        "applied": request.apply,
        "block": saved,
        "validation": validate_block(saved),
        "report": report,
        "cable_metric": "manhattan",
    }


@router.post("/{project_id}/its-design/blocks/{block_id}/connections/assign-trackers")
def assign_tracker_connections(project_id: str, block_id: str, body: dict):
    project = _require_project(project_id)
    tracker_ids = list(body.get("tracker_ids") or [])
    parent_id = body.get("parent_id")
    allow_over = bool(body.get("allow_over"))
    block, error = assign_trackers(
        _require_block(project, block_id), tracker_ids, parent_id, allow_over=allow_over
    )
    if error and not allow_over:
        raise HTTPException(status_code=400, detail=error)
    saved = _save_block(project, block)
    return {
        "block": saved,
        "validation": validate_block(saved),
        "warning": error,
    }


@router.post("/{project_id}/its-design/blocks/{block_id}/connections/auto-assign")
def auto_assign_connections(project_id: str, block_id: str, body: ItsAutoAssignRequest | None = None):
    project = _require_project(project_id)
    level_id = body.level_id if body else None
    block, unassigned = auto_assign_nearest(_require_block(project, block_id), level_id)
    saved = _save_block(project, block)
    leftover = sum(len(v) for v in unassigned.values())
    return {
        "block": saved,
        "validation": validate_block(saved),
        "unassigned": unassigned,
        "unassigned_count": leftover,
        "cable_metric": "manhattan",
    }


@router.post("/{project_id}/its-design/blocks/{block_id}/connections/optimize")
def optimize_connections(project_id: str, block_id: str, body: ItsOptimizeRequest | None = None):
    project = _require_project(project_id)
    block = _require_block(project, block_id)
    request = body or ItsOptimizeRequest()
    try:
        proposed, result = optimize_block(block, request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    proposed = lock_tracker_geometry(block, proposed)
    if request.apply:
        saved = _save_block(project, proposed)
        return {
            "applied": True,
            "block": saved,
            "preview": result,
            "validation": validate_block(saved),
            "cable_metric": "manhattan",
        }
    # Persist dialog defaults only; layout is unchanged until Apply.
    settings_only = block.model_copy(update={"optimize_settings": result.settings})
    _save_block(project, settings_only)
    return {
        "applied": False,
        "block": proposed,
        "preview": result,
        "validation": validate_block(proposed),
        "cable_metric": "manhattan",
    }


@router.get("/{project_id}/assets")
def get_plant_assets(project_id: str, block_id: str | None = Query(default=None)):
    project = _require_project(project_id)
    rows = list_project_assets(project, block_id=block_id)
    return {
        "coord_space": default_coord_space(project),
        "crs": project.crs,
        "count": len(rows),
        "assets": rows,
    }


@router.get("/{project_id}/assets/export")
def export_plant_assets(project_id: str, coord: str | None = Query(default=None)):
    project = _require_project(project_id)
    space = coord if coord in ("crs", "local") else None
    return _xlsx_response(build_assets_workbook(project, coord_space=space), "plant_assets.xlsx")


@router.post("/{project_id}/assets/parse")
async def parse_plant_assets(
    project_id: str,
    file: UploadFile = File(...),
    coord: str | None = Query(default=None),
):
    project = _require_project(project_id)
    data = await _read_xlsx(file)
    try:
        parsed = parse_assets_workbook(
            data, project, coord_space=coord if coord in ("crs", "local") else None
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return parsed["preview"]


@router.post("/{project_id}/assets/import")
async def import_plant_assets(
    project_id: str,
    file: UploadFile = File(...),
    coord: str | None = Query(default=None),
    update_existing: bool = Query(default=True),
    create_new: bool = Query(default=True),
    delete_missing: bool = Query(default=False),
):
    project = _require_project(project_id)
    data = await _read_xlsx(file)
    try:
        parsed = parse_assets_workbook(
            data, project, coord_space=coord if coord in ("crs", "local") else None
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    result = apply_assets_workbook(
        project,
        parsed,
        update_existing=update_existing,
        create_new=create_new,
        delete_missing=delete_missing,
    )
    if not result["applied"]:
        return {"applied": False, "preview": result["preview"], "project": project}
    saved = storage.save_project(result["project"])
    return {
        "applied": True,
        "preview": result["preview"],
        "created_ids": result.get("created_ids", []),
        "deleted_ids": result.get("deleted_ids", []),
        "project": saved,
        "validation": result.get("validation"),
    }


@router.patch("/{project_id}/assets/{asset_id}")
def patch_plant_asset(project_id: str, asset_id: str, body: ItsAssetPatch):
    project = _require_project(project_id)
    data = body.model_dump(exclude_unset=True)
    coord = data.pop("coord_space", None) or "local"
    clear_parent = data.pop("clear_parent", False)
    try:
        apply_asset_patch(
            project,
            asset_id,
            {**data, "clear_parent": clear_parent},
            coord_space=coord,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    saved = storage.save_project(project)
    return {"project": saved, "assets": list_project_assets(saved)}


@router.post("/{project_id}/assets/offset")
def offset_plant_assets(project_id: str, body: ItsAssetOffsetRequest):
    project = _require_project(project_id)
    offset_assets(project, body.ids, body.dx, body.dy, coord_space=body.coord_space)
    saved = storage.save_project(project)
    return {"project": saved, "assets": list_project_assets(saved)}
