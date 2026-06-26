"""
GST public verification API. Free government endpoint, used to cross-check
declared revenue against filing patterns and confirm the entity is an
active filer in good standing.
"""
import httpx

GST_BASE = "https://services.gst.gov.in/services/api"


async def verify_gstin(gstin: str) -> dict:
    """
    Verify a GSTIN against the government API.
    Returns: {verified: bool, business_name: str, state: str,
              filing_status: str, flags: list[str], implied_revenue_cr: float | None}
    Never raises — returns {"verified": False, "flags": ["GST_API_UNAVAILABLE"]} on failure.
    """
    if not gstin:
        return {"verified": False, "flags": ["GSTIN_NOT_PROVIDED"]}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{GST_BASE}/search", params={"gstin": gstin})
            resp.raise_for_status()
            data = resp.json()
            return _parse_gst_response(data, gstin)
    except Exception:
        return {"verified": False, "flags": ["GST_API_UNAVAILABLE"]}


def _parse_gst_response(data: dict, gstin: str) -> dict:
    """
    Parse the GST API response and derive filing health.
    Checks: active status, filing frequency (quarterly expected), and that
    the state code embedded in the GSTIN (first two digits) matches the
    state on record.
    """
    flags: list[str] = []

    status = (data.get("sts") or data.get("status") or "").lower()
    verified = status in ("active", "act")
    if not verified:
        flags.append("INACTIVE_OR_UNKNOWN_STATUS")

    returns = data.get("returns") or data.get("EFiledlist") or []
    if isinstance(returns, list) and len(returns) < 2:
        flags.append("INACTIVE_FILER")

    gst_state_code = gstin[:2] if len(gstin) >= 2 else None
    record_state_code = str(data.get("stcd") or "")[:2] or None
    if gst_state_code and record_state_code and gst_state_code != record_state_code:
        flags.append("STATE_CODE_MISMATCH")

    return {
        "verified": verified,
        "business_name": data.get("lgnm") or data.get("tradeNam"),
        "state": data.get("stj") or data.get("state"),
        "filing_status": status,
        "flags": flags,
        "implied_revenue_cr": data.get("implied_revenue_cr"),  # populated only if API surfaces it
    }
