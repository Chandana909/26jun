"""
Live peer metadata from yfinance. No hardcoded tickers, sectors, or multiples
anywhere in this file — everything is fetched at call time.

All functions here are SYNCHRONOUS (yfinance itself is sync/blocking).
Callers in async code MUST wrap every call with asyncio.to_thread(...).
Never call these directly from an `async def` without that wrapper.
"""
from datetime import datetime, timezone

import yfinance as yf

from app.models import PeerData

INR_CR_DIVISOR = 1e7  # 1 Crore INR = 10,000,000 INR; yfinance returns absolute INR


def get_peer_metadata(ticker: str) -> PeerData | None:
    """
    Pull live financial and company metadata from yfinance for one ticker.
    Returns None if the ticker is invalid or data is insufficient.
    Never raises — every failure path returns None.
    """
    try:
        t = yf.Ticker(ticker)
        info = t.info
        if not info or info.get("regularMarketPrice") is None:
            return None

        ev = info.get("enterpriseValue")
        rev = info.get("totalRevenue")
        ebitda = info.get("ebitda")

        return PeerData(
            ticker=ticker,
            company_name=info.get("shortName") or info.get("longName") or ticker,
            sector=info.get("sector"),
            industry=info.get("industry"),
            market_cap_cr=_to_cr(info.get("marketCap")),
            enterprise_value_cr=_to_cr(ev),
            revenue_cr=_to_cr(rev),
            ebitda_cr=_to_cr(ebitda),
            ev_ebitda=info.get("enterpriseToEbitda"),
            ev_revenue=info.get("enterpriseToRevenue"),
            ebitda_margin=info.get("ebitdaMargins"),
            revenue_growth=info.get("revenueGrowth"),
            country=info.get("country"),
            business_summary=(info.get("longBusinessSummary") or "")[:600],
            employee_count=info.get("fullTimeEmployees"),
            data_fetched_at=datetime.now(timezone.utc).isoformat(),
        )
    except Exception:
        return None


def get_ticker_sector_industry_keys(ticker: str) -> tuple[str | None, str | None]:
    """Return (sectorKey, industryKey) for a resolved ticker. Never raises."""
    try:
        info = yf.Ticker(ticker).info
        return info.get("sectorKey"), info.get("industryKey")
    except Exception:
        return None, None


def resolve_ticker(company_name: str) -> str | None:
    """
    Resolve a company name to a ticker symbol using yfinance search.
    Prefers .NS (NSE) then .BO (BSE) then whatever comes back first.
    Returns None on failure.
    """
    try:
        results = yf.Search(company_name, max_results=5).quotes
        if not results:
            return None
        for r in results:
            sym = r.get("symbol", "")
            if sym.endswith(".NS") or sym.endswith(".BO"):
                return sym
        return results[0].get("symbol")
    except Exception:
        return None


def get_sector_industry_tickers(
    sector_key: str | None,
    industry_key: str | None,
) -> list[str]:
    """
    Expand a sector/industry key to a list of candidate tickers.
    Returns a deduplicated list, order-preserved. Returns [] on total failure.
    """
    tickers: list[str] = []
    try:
        if sector_key:
            sec = yf.Sector(sector_key)
            tickers += sec.top_companies.index.tolist()
    except Exception:
        pass
    try:
        if industry_key:
            ind = yf.Industry(industry_key)
            tickers += ind.top_companies.index.tolist()
    except Exception:
        pass
    return list(dict.fromkeys(tickers))


def _to_cr(value: float | None) -> float | None:
    """Convert absolute INR (as returned by yfinance) to Crore INR."""
    if value is None:
        return None
    return round(value / INR_CR_DIVISOR, 2)
