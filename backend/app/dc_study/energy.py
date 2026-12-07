"""PVsyst hourly import and H_eq (method A)."""

from __future__ import annotations

import csv
import io
import math
import re
from typing import Optional

from openpyxl import load_workbook

from app.dc_study.models import EnergyProfile, PvsystMeta

_PNOM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*_?\s*MWp", re.I)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def _pick_col(headers: list[str], *needles: str) -> Optional[str]:
    norms = {_norm(h): h for h in headers}
    for needle in needles:
        n = _norm(needle)
        for key, orig in norms.items():
            if n in key:
                return orig
    return None


def _to_float(value: object) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return float(value)
    text = str(value).strip().replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_rows(headers: list[str], rows: list[list[object]], filename: str, pnom_dc_kwp: Optional[float]) -> EnergyProfile:
    date_col = _pick_col(headers, "date", "time")
    e_col = _pick_col(headers, "EArray")
    if e_col is None:
        raise ValueError("PVsyst file must include an EArray column.")
    t_amb_col = _pick_col(headers, "T_Amb", "Tamb")
    t_arr_col = _pick_col(headers, "TArray")
    ohm_col = _pick_col(headers, "OhmLoss")
    e_idx = headers.index(e_col)
    t_amb_idx = headers.index(t_amb_col) if t_amb_col in headers else None
    t_arr_idx = headers.index(t_arr_col) if t_arr_col in headers else None
    ohm_idx = headers.index(ohm_col) if ohm_col in headers else None

    powers: list[float] = []
    t_ambs: list[float] = []
    t_arrs: list[float] = []
    ohms: list[float] = []
    for row in rows:
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue
        if e_idx >= len(row):
            continue
        p = _to_float(row[e_idx])
        if p is None:
            continue
        powers.append(p)
        if t_amb_idx is not None and t_amb_idx < len(row):
            t = _to_float(row[t_amb_idx])
            if t is not None:
                t_ambs.append(t)
        if t_arr_idx is not None and t_arr_idx < len(row):
            t = _to_float(row[t_arr_idx])
            if t is not None:
                t_arrs.append(t)
        if ohm_idx is not None and ohm_idx < len(row):
            o = _to_float(row[ohm_idx])
            ohms.append(0.0 if o is None else o)

    if not powers:
        raise ValueError("No hourly EArray rows found.")

    pnom = pnom_dc_kwp
    if not pnom:
        pnom = 459681.0
    heq = sum((p / pnom) ** 2 for p in powers)
    e_sum = sum(powers)
    ohm_sum = sum(ohms) if ohms else 0.0
    ohm_pct = (ohm_sum / (e_sum + ohm_sum) * 100.0) if (e_sum + ohm_sum) else None
    flh = e_sum / pnom if pnom else None
    inconsistencies: list[str] = []
    variant = ""
    return EnergyProfile(
        method="loss_factor_hours",
        source="pvsyst_hourly_csv",
        heq_h=heq,
        full_load_hours_h=flh,
        pvsyst=PvsystMeta(
            file=filename,
            variant=variant,
            pnom_dc_kwp=pnom,
            columns_used={
                "time": date_col or "date",
                "p_kw": "EArray",
                "t_amb": "T_Amb",
                "t_array": "TArray" if t_arr_col else "",
                "ohm": "OhmLoss" if ohm_col else "",
            },
            pvsyst_ohmic_loss_pct=ohm_pct,
            inconsistencies=inconsistencies,
            t_amb_min_c=min(t_ambs) if t_ambs else None,
            t_array_max_c=max(t_arrs) if t_arrs else None,
            n_hours=len(powers),
        ),
    )


def detect_pvsyst_inconsistencies(variant: str, module_pmp_w: float, dc_ac: float, pitch_m: Optional[float]) -> list[str]:
    notes: list[str] = []
    text = variant or ""
    if re.search(r"630\s*W", text, re.I) and abs(module_pmp_w - 630) > 1:
        notes.append("Module 630 W vs 655 W in study")
    if "1.17" in text.replace(",", "."):
        notes.append("DC/AC 1.17 vs 1.234/1.246")
    if re.search(r"pitch[_\s]*5\.1", text, re.I) or "5.1m" in text.replace(" ", "").lower():
        notes.append("pitch 5.1 m vs 5.2 m (DXF)")
    if re.search(r"459[.,]?681", text) or "MWp" in text:
        notes.append("Plant-level run (459.681 MWp), not one block")
    return notes


def parse_pvsyst_bytes(data: bytes, filename: str, pnom_dc_kwp: Optional[float] = None) -> EnergyProfile:
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        header_row = None
        body: list[list[object]] = []
        for raw in rows_iter:
            cells = list(raw)
            joined = " ".join(str(c) for c in cells if c is not None)
            if header_row is None:
                if "date" in joined.lower() and "earray" in joined.lower().replace(" ", ""):
                    header_row = [str(c) if c is not None else "" for c in cells]
                continue
            body.append(cells)
        if header_row is None:
            raise ValueError("Could not find a PVsyst header row (date + EArray).")
        profile = _parse_rows(header_row, body, filename, pnom_dc_kwp)
        wb.close()
        return profile

    text = data.decode("utf-8-sig", errors="replace")
    sample = text[:4000]
    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    reader = csv.reader(io.StringIO(text), dialect)
    header_row = None
    body = []
    for row in reader:
        joined = " ".join(row)
        if header_row is None:
            if "date" in joined.lower() and "earray" in joined.lower().replace(" ", ""):
                header_row = row
            continue
        body.append(row)
    if header_row is None:
        raise ValueError("Could not find a PVsyst header row (date + EArray).")
    return _parse_rows(header_row, body, filename, pnom_dc_kwp)


def heq_from_powers(powers_kw: list[float], pnom_dc_kwp: float) -> float:
    if pnom_dc_kwp <= 0:
        raise ValueError("P_nom must be > 0")
    return float(sum((p / pnom_dc_kwp) ** 2 for p in powers_kw))
