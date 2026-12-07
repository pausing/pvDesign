"""NPV of DC losses (SPEC §9.7)."""

from __future__ import annotations

from typing import Optional

from app.dc_study.models import Economics, LintItem


def economics_complete(econ: Economics) -> bool:
    return all(
        v is not None
        for v in (
            econ.energy_price_per_mwh,
            econ.escalation_pct_per_year,
            econ.discount_rate_pct,
            econ.life_years,
            econ.degradation_pct_per_year,
        )
    )


def econ_missing_lint() -> LintItem:
    return LintItem(
        code="ECON_MISSING",
        severity="fail",
        message_es="Faltan parámetros económicos (precio energía, tasa, vida, escalación, degradación).",
        message_en="Economics fields missing (energy price, discount rate, life, escalation, degradation).",
        auto_fixable=False,
    )


def npv_losses(
    e_loss_mwh: float,
    energy_price_per_mwh: float,
    discount_rate_pct: float,
    escalation_pct_per_year: float,
    degradation_pct_per_year: float,
    life_years: float,
) -> float:
    """NPV_loss = Σ_y E · (1−d)^{2(y−1)} · c · (1+e)^{y−1} / (1+r)^y"""
    r = discount_rate_pct / 100.0
    e = escalation_pct_per_year / 100.0
    d = degradation_pct_per_year / 100.0
    n = int(round(life_years))
    total = 0.0
    for y in range(1, n + 1):
        energy_y = e_loss_mwh * (1.0 - d) ** (2 * (y - 1))
        price_y = energy_price_per_mwh * (1.0 + e) ** (y - 1)
        total += energy_y * price_y / ((1.0 + r) ** y)
    return total


def npv_per_watt_stc(heq_h: float, econ: Economics) -> Optional[float]:
    """NPV of 1 W of STC I²R loss, method A: E = P_stc · H_eq / 1000 kWh = H_eq/1e6 MWh per W."""
    if not economics_complete(econ) or heq_h <= 0:
        return None
    e_mwh = heq_h / 1_000_000.0
    return npv_losses(
        e_mwh,
        econ.energy_price_per_mwh or 0.0,
        econ.discount_rate_pct or 0.0,
        econ.escalation_pct_per_year or 0.0,
        econ.degradation_pct_per_year or 0.0,
        econ.life_years or 0.0,
    )
