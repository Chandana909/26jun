"""
Data fetch node: runs all external data sources concurrently once the
profile is complete — InstaFinancials, Tofler, GST verification, and the
Selenium website/Google scrape. Every fetch is independently fail-soft;
a failure in one source never blocks the others or crashes the graph.
"""
import asyncio

from app.agents.state import ValuationState
from app.config import settings
from app.services import gst_api, instafinancials, selenium_scraper, tofler


async def data_fetch_node(state: ValuationState) -> ValuationState:
    profile = state["profile"]
    if profile is None:
        state["error_log"].append("data_fetch_node_called_without_profile")
        state["current_stage"] = "interview"
        return state

    tasks: dict[str, asyncio.Task] = {}

    if profile.cin:
        tasks["insta"] = asyncio.create_task(
            instafinancials.fetch_company_financials(profile.cin, settings.INSTAFINANCIALS_API_KEY)
        )
    else:
        tasks["tofler_lookup"] = asyncio.create_task(tofler.lookup_company(profile.company_name))

    if profile.gstin:
        tasks["gst"] = asyncio.create_task(gst_api.verify_gstin(profile.gstin))

    if profile.company_website:
        tasks["website"] = asyncio.create_task(
            asyncio.to_thread(selenium_scraper.scrape_company_website, profile.company_website)
        )

    tasks["google"] = asyncio.create_task(
        asyncio.to_thread(selenium_scraper.google_search_company, profile.company_name, profile.city)
    )

    results = await asyncio.gather(*tasks.values(), return_exceptions=True)
    by_key = dict(zip(tasks.keys(), results))

    def safe(key, default=None):
        val = by_key.get(key, default)
        if isinstance(val, Exception):
            state["error_log"].append(f"data_fetch_{key}_failed: {val}")
            return default
        return val

    insta_result = safe("insta")
    if insta_result:
        state["instafinancials_data"] = insta_result

    tofler_lookup = safe("tofler_lookup")
    if tofler_lookup:
        state["tofler_data"] = tofler_lookup
        cin = tofler_lookup.get("cin")
        if cin:
            try:
                insta_via_cin = await instafinancials.fetch_company_financials(
                    cin, settings.INSTAFINANCIALS_API_KEY
                )
                if insta_via_cin:
                    state["instafinancials_data"] = insta_via_cin
            except Exception as e:
                state["error_log"].append(f"insta_followup_failed: {e}")

    gst_result = safe("gst")
    if gst_result:
        state["gst_verified"] = bool(gst_result.get("verified"))
        state["gst_flags"] = gst_result.get("flags", [])

    website_result = safe("website")
    if website_result:
        state["scraped_website"] = website_result

    google_result = safe("google")
    if google_result:
        state["scraped_google"] = google_result

    state["current_stage"] = "peers"
    return state
