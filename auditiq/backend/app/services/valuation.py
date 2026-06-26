"""
Deterministic valuation engine. NO LLM calls. NO external network calls.
Pure Python math over already-fetched peer data. This module is the single
source of truth for every number that ends up in a report.
"""
from datetime import datetime, timezone
from statistics import median

from app.models import CompanyProfile, PeerData, ValuationResult


def compute_valuation(
    profile: CompanyProfile,
    peers: list[PeerData],
    anchors: list[str],
    universe_size: int,
) -> ValuationResult:
    """
    Deterministic valuation. No LLM. No external calls.
    Raises ValueError if there is no usable peer multiple at all — callers
    must catch this and surface it as a hard stop, not paper over it.
    """
    listed = [p for p in peers if not p.is_private]
    private = [p for p in peers if p.is_private]

    listed_ev_ebitda = [p.ev_ebitda for p in listed if p.ev_ebitda and p.ev_ebitda > 0]
    listed_ev_revenue = [p.ev_revenue for p in listed if p.ev_revenue and p.ev_revenue > 0]
    priv_ev_ebitda = [p.ev_ebitda for p in private if p.ev_ebitda and p.ev_ebitda > 0]

    blended = False
    ev_ebitda_low = ev_ebitda_mid = ev_ebitda_high = None
    ev_revenue_low = ev_revenue_mid = ev_revenue_high = None

    if listed_ev_ebitda or priv_ev_ebitda:
        primary_method = "EV/EBITDA"

        if priv_ev_ebitda:
            blended_mid = 0.75 * median(listed_ev_ebitda or [0]) + 0.25 * median(priv_ev_ebitda)
            blended = True
        else:
            blended_mid = median(listed_ev_ebitda)

        multiples = listed_ev_ebitda or priv_ev_ebitda
        target_base = profile.ebitda_cr

        ev_ebitda_low = _quantile(multiples, 0.25)
        ev_ebitda_mid = blended_mid
        ev_ebitda_high = _quantile(multiples, 0.75)

        ev_low = ev_ebitda_low * target_base
        ev_mid = ev_ebitda_mid * target_base
        ev_high = ev_ebitda_high * target_base

    elif listed_ev_revenue:
        primary_method = "EV/Revenue"
        multiples = listed_ev_revenue
        target_base = profile.revenue_cr

        ev_revenue_low = _quantile(multiples, 0.25)
        ev_revenue_mid = median(multiples)
        ev_revenue_high = _quantile(multiples, 0.75)

        ev_low = ev_revenue_low * target_base
        ev_mid = ev_revenue_mid * target_base
        ev_high = ev_revenue_high * target_base

    else:
        raise ValueError(
            "Insufficient peer data for valuation. "
            "No usable EV/EBITDA or EV/Revenue multiples found."
        )

    def to_equity(ev: float) -> float:
        return ev - profile.total_debt_cr + profile.cash_cr

    disc = _discount_rate(profile.revenue_cr)
    disc_reason = (
        f"Private company illiquidity discount of {int(disc * 100)}% applied. "
        f"Rate based on revenue band {profile.revenue_band.value}: "
        f"<10Cr=30%, 10-50Cr=25%, >50Cr=20%."
    )

    return ValuationResult(
        equity_value_low_cr=round(to_equity(ev_low) * (1 - disc), 2),
        equity_value_mid_cr=round(to_equity(ev_mid) * (1 - disc), 2),
        equity_value_high_cr=round(to_equity(ev_high) * (1 - disc), 2),
        ev_ebitda_low=ev_ebitda_low,
        ev_ebitda_mid=ev_ebitda_mid,
        ev_ebitda_high=ev_ebitda_high,
        ev_revenue_low=ev_revenue_low,
        ev_revenue_mid=ev_revenue_mid,
        ev_revenue_high=ev_revenue_high,
        primary_method=primary_method,
        private_discount_applied=disc,
        discount_reason=disc_reason,
        peer_count_used=len(peers),
        peers_used=[p.ticker for p in peers],
        ev_multiples_raw=multiples,
        anchor_companies_used=anchors,
        universe_size=universe_size,
        data_fetched_at=datetime.now(timezone.utc).isoformat(),
        blended=blended,
    )


def _discount_rate(revenue_cr: float) -> float:
    if revenue_cr < 10:
        return 0.30
    if revenue_cr < 50:
        return 0.25
    return 0.20


def _quantile(data: list[float], q: float) -> float:
    """Simple linear-interpolation quantile, pure Python (no numpy)."""
    sorted_data = sorted(data)
    n = len(sorted_data)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_data[0]
    idx = q * (n - 1)
    lo, hi = int(idx), min(int(idx) + 1, n - 1)
    return sorted_data[lo] + (idx - lo) * (sorted_data[hi] - sorted_data[lo])
