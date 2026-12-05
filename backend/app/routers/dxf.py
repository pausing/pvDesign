from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.dxf_import import (
    MAX_DXF_BYTES,
    apply_preview_to_project,
    build_preview,
    inspect_doc,
    open_dxf,
    reject_dwg,
    save_upload,
    session_filename,
    session_path,
)
from app.its_design import find_block, prepare_block
from app.models import DxfApplyRequest, DxfPreviewRequest, ItsDesign, Project
from app import storage

router = APIRouter(prefix="/api/projects", tags=["dxf"])


def _require_project(project_id: str) -> Project:
    project = storage.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.its_design is None:
        project.its_design = ItsDesign()
    return project


async def _read_dxf(file: UploadFile) -> bytes:
    filename = file.filename or "layout.dxf"
    head = await file.read(16)
    dwg = reject_dwg(filename, head)
    if dwg:
        raise HTTPException(status_code=400, detail=dwg)
    chunks = [head]
    size = len(head)
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > MAX_DXF_BYTES:
            raise HTTPException(status_code=413, detail="DXF larger than 50 MB.")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    return data


@router.post("/{project_id}/dxf/inspect")
async def inspect_dxf(project_id: str, file: UploadFile = File(...)):
    _require_project(project_id)
    data = await _read_dxf(file)
    filename = file.filename or "layout.dxf"
    if not filename.lower().endswith(".dxf"):
        raise HTTPException(
            status_code=400,
            detail="Upload a .dxf file. DWG is not supported — save as DXF first.",
        )
    token = save_upload(data, filename)
    try:
        doc = open_dxf(session_path(token))
        info = inspect_doc(doc, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    info["token"] = token
    return info


def _preview_payload(project_id: str, body: DxfPreviewRequest) -> dict:
    _require_project(project_id)
    try:
        path = session_path(body.token)
        doc = open_dxf(path)
        preview = build_preview(doc, body, session_filename(body.token))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    public = {k: v for k, v in preview.items() if k not in ("trackers", "boundaries", "boxes", "its")}
    return {"preview": public, "token": body.token}


@router.post("/{project_id}/dxf/preview")
def preview_dxf(project_id: str, body: DxfPreviewRequest):
    return _preview_payload(project_id, body)


@router.post("/{project_id}/dxf/apply")
def apply_dxf(project_id: str, body: DxfApplyRequest):
    project = _require_project(project_id)
    try:
        path = session_path(body.token)
        doc = open_dxf(path)
        preview = build_preview(doc, body, session_filename(body.token))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not preview["tracker_count"]:
        raise HTTPException(
            status_code=400,
            detail=preview["warnings"][-1] if preview["warnings"] else "No trackers to import.",
        )
    updated = apply_preview_to_project(project, preview, body)
    saved = storage.save_project(updated)
    block = None
    if body.block_id:
        block = find_block(saved.its_design, body.block_id)
        if block:
            block = prepare_block(block)
    public = {k: v for k, v in preview.items() if k not in ("trackers", "boundaries", "boxes", "its")}
    return {
        "applied": True,
        "preview": public,
        "project": saved,
        "block": block,
        "crs": saved.crs,
    }
