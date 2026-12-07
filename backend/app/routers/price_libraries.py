from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from app.dc_study.export_xlsx import parse_price_library_xlsx, price_library_workbook
from app.dc_study.models import PriceLibrary
from app.dc_study.price_store import create_library, delete_library, get_library, list_libraries, save_library
from app.http_files import attachment_headers
from app.seed import utc_now

router = APIRouter(prefix="/api/price-libraries", tags=["price-libraries"])


@router.get("")
def list_price_libraries():
    return list_libraries()


@router.post("", status_code=201)
def post_price_library(body: PriceLibrary | None = None, name: str | None = None):
    if body is not None:
        if not body.created_at:
            body.created_at = utc_now()
        return save_library(body)
    return create_library(name or "Biblioteca de precios")


@router.get("/{lid}")
def get_price_library(lid: str):
    lib = get_library(lid)
    if lib is None:
        raise HTTPException(status_code=404, detail="Price library not found")
    return lib


@router.put("/{lid}")
def put_price_library(lid: str, body: PriceLibrary):
    body.id = lid
    return save_library(body)


@router.delete("/{lid}", status_code=204)
def delete_price_library(lid: str):
    if not delete_library(lid):
        raise HTTPException(status_code=404, detail="Price library not found")


@router.get("/{lid}/export")
def export_price_library(lid: str):
    lib = get_library(lid)
    if lib is None:
        raise HTTPException(status_code=404, detail="Price library not found")
    data = price_library_workbook(lib)
    filename = f"{lib.name.replace(' ', '_')}.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=attachment_headers(filename),
    )


@router.post("/{lid}/import")
async def import_price_library(lid: str, file: UploadFile = File(...)):
    lib = get_library(lid)
    if lib is None:
        raise HTTPException(status_code=404, detail="Price library not found")
    raw = await file.read()
    items = parse_price_library_xlsx(raw)
    lib.items = items
    return save_library(lib)
