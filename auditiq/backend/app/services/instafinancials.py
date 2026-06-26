"""
InstaFinancials async client — the primary source for private company
financial data. This is the ONLY place in the codebase that knows about
InstaFinancials' actual field names; every other module sees only the
normalized dict returned by _parse_response.

NOTE: the exact response schema below is InstaFinancials' documented v2
shape as of integration time. If their schema changes, only this file
needs to change.
"""
import httpx

from app.config import settings

INSTA_BASE = "https://api.instafinancials.com/v2"


async def fetch_company_financials(cin: str, api_key: str | None = None) -> dict | None:
    """
    Fetch FY22/23/24 financials from InstaFinancials by CIN.
    Returns None on any failure — caller handles fallback. Never raises.
    """
    key = api_key or settings.INSTAFINANCIALS_API_KEY
    if not key or not cin:
        return None
    try:
        headers = {"Authorization": f"Bearer {key}"}
        params = {"cin": cin, "years": 3, "include_ratios": True}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{INSTA_BASE}/company/financials", headers=headers, params=params)
            resp.raise_for_status()
            return _parse_response(resp.json())
    except Exception:
        return None


async def fetch_private_peers(sector: str, revenue_band: str, api_key: str | None = None) -> list[dict]:
    """
    Use InstaFinancials' peer screening endpoint to find private comparables
    in the same sector/revenue band. Returns [] on failure.
    """
    key = api_key or settings.INSTAFINANCIALS_API_KEY
    if not key:
        return []
    try:
        headers = {"Authorization": f"Bearer {key}"}
        params = {"sector": sector, "revenue_band": revenue_band, "limit": 10}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{INSTA_BASE}/company/peers", headers=headers, params=params)
            resp.raise_for_status()
            data = resp.json()
            return data.get("companies", []) if isinstance(data, dict) else []
    except Exception:
        return []


def _parse_response(raw: dict) -> dict:
    """
    Normalize an InstaFinancials /company/financials response to Deloitte's
    internal schema. All monetary values are normalized to Crore INR.

    Expected internal output keys:
      revenue_cr, ebitda_cr, pat_cr, total_debt_cr, ebitda_margin,
      pat_margin, revenue_growth_3yr, fixed_assets_cr, current_ratio, de_ratio
    """
    try:
        latest = (raw.get("financials") or [])[0]
    except (IndexError, AttributeError, TypeError):
        return {}

    def cr(value):
        if value is None:
            return None
        return round(value / 1e7, 2) if value > 1e5 else round(value, 2)

    ratios = latest.get("ratios", {}) if isinstance(latest, dict) else {}

    return {
        "revenue_cr": cr(latest.get("total_revenue")),
        "ebitda_cr": cr(latest.get("ebitda")),
        "pat_cr": cr(latest.get("profit_after_tax")),
        "total_debt_cr": cr(latest.get("total_debt")),
        "ebitda_margin": ratios.get("ebitda_margin"),
        "pat_margin": ratios.get("pat_margin"),
        "revenue_growth_3yr": ratios.get("revenue_cagr_3yr"),
        "fixed_assets_cr": cr(latest.get("fixed_assets")),
        "current_ratio": ratios.get("current_ratio"),
        "de_ratio": ratios.get("debt_to_equity"),
        "fiscal_year": latest.get("fiscal_year"),
    }
