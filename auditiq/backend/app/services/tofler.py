"""
Tofler identity/MCA lookup. Free tier, no auth required for basic search.
Used both to verify legal status (struck-off, dissolved, etc.) and to
resolve a CIN when the founder doesn't supply one directly.
"""
import httpx

TOFLER_SEARCH = "https://www.tofler.in/api/company/search"


async def lookup_company(company_name: str) -> dict | None:
    """
    Free-tier Tofler lookup by company name.
    Returns: {cin, legal_name, registration_date, company_type,
              registered_address, status, directors[]}
    Returns None on failure or no match. Never raises.
    """
    if not company_name:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(TOFLER_SEARCH, params={"query": company_name, "limit": 3})
            resp.raise_for_status()
            results = resp.json().get("companies", [])
            return results[0] if results else None
    except Exception:
        return None
