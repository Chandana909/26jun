"""
All 10 forensic integrity checks. Pure deterministic Python — no LLM calls.
Every flag is always returned (triggered True or False) so the report
carries a complete audit trail of what was checked, not just what fired.
"""
from datetime import date
from statistics import median

from app.models import CompanyProfile, ForensicFlag, PeerData


def run_all_flags(
    profile: CompanyProfile,
    instafinancials_data: dict | None,
    gst_result: dict | None,
    tofler_data: dict | None,
    scraped_website: dict | None,
    peers: list[PeerData],
) -> list[ForensicFlag]:
    return [
        _f01_revenue_gst_mismatch(profile, gst_result),
        _f02_inactive_gst_filer(gst_result),
        _f03_struck_off_entity(tofler_data),
        _f04_margin_outlier(profile, peers),
        _f05_debt_understatement(profile, instafinancials_data),
        _f06_director_red_flag(tofler_data),
        _f07_revenue_concentration(profile, scraped_website),
        _f08_age_revenue_mismatch(profile),
        _f09_website_sector_mismatch(profile, scraped_website),
        _f10_no_web_presence(profile, scraped_website),
    ]


def _f01_revenue_gst_mismatch(profile, gst_result) -> ForensicFlag:
    triggered = False
    detail = "GST verification not available or GSTIN not provided."
    if gst_result and gst_result.get("verified") and gst_result.get("implied_revenue_cr"):
        implied = gst_result["implied_revenue_cr"]
        declared = profile.revenue_cr
        if implied > 0 and declared / implied > 1.5:
            triggered = True
            detail = (
                f"Declared revenue ₹{declared}Cr is {declared / implied:.1f}x "
                f"the implied revenue ₹{implied:.1f}Cr from GST filing frequency."
            )
    return ForensicFlag(
        flag_id="F-01",
        name="Revenue–GST Mismatch",
        severity="HIGH",
        triggered=triggered,
        detail=detail,
        recommendation="Request GST returns for last 4 quarters. Reconcile with declared revenue.",
        source="GST API",
    )


def _f02_inactive_gst_filer(gst_result) -> ForensicFlag:
    triggered = False
    detail = "GST not verified or GSTIN not provided."
    if gst_result and gst_result.get("verified"):
        if "INACTIVE_FILER" in (gst_result.get("flags") or []):
            triggered = True
            detail = "GSTIN is registered but shows no returns filed in the last 2 quarters."
    return ForensicFlag(
        flag_id="F-02",
        name="Inactive GST Filer",
        severity="HIGH",
        triggered=triggered,
        detail=detail,
        recommendation="Confirm whether company is dormant, under restructuring, or has changed GSTIN.",
        source="GST API",
    )


def _f03_struck_off_entity(tofler_data) -> ForensicFlag:
    triggered = False
    detail = "MCA status not verified."
    if tofler_data:
        status = (tofler_data.get("status") or "").lower()
        if "struck" in status or "nclt" in status or "dissolved" in status:
            triggered = True
            detail = f"MCA/Tofler shows company status as: {tofler_data.get('status')}"
    return ForensicFlag(
        flag_id="F-03",
        name="Struck-Off or Dissolved Entity",
        severity="HIGH",
        triggered=triggered,
        detail=detail,
        recommendation="Do not proceed with valuation. Verify legal status with MCA directly.",
        source="Tofler API",
    )


def _f04_margin_outlier(profile, peers) -> ForensicFlag:
    triggered = False
    detail = "Insufficient peer data for margin comparison."
    if peers:
        peer_margins = [
            (p.ebitda_margin * 100 if p.ebitda_margin and p.ebitda_margin < 1 else p.ebitda_margin or 0)
            for p in peers
            if p.ebitda_margin
        ]
        if peer_margins:
            sector_median = median(peer_margins)
            if sector_median > 0 and profile.ebitda_margin > sector_median * 1.4:
                triggered = True
                detail = (
                    f"Declared EBITDA margin {profile.ebitda_margin:.1f}% is "
                    f"{profile.ebitda_margin / sector_median:.1f}x the peer median "
                    f"of {sector_median:.1f}%."
                )
            else:
                detail = (
                    f"Declared EBITDA margin {profile.ebitda_margin:.1f}% is within range "
                    f"of peer median {sector_median:.1f}%."
                )
    return ForensicFlag(
        flag_id="F-04",
        name="EBITDA Margin Outlier",
        severity="MEDIUM",
        triggered=triggered,
        detail=detail,
        recommendation="Request itemised P&L. Understand source of margin advantage.",
        source="yfinance peer comparison",
    )


def _f05_debt_understatement(profile, instafinancials_data) -> ForensicFlag:
    triggered = False
    detail = "InstaFinancials data not available for debt cross-check."
    if instafinancials_data:
        reported_debt = instafinancials_data.get("total_debt_cr", 0) or 0
        declared_debt = profile.total_debt_cr
        if reported_debt > 0 and declared_debt == 0:
            triggered = True
            detail = (
                f"Founder declared zero debt but InstaFinancials shows "
                f"₹{reported_debt:.1f}Cr outstanding debt on balance sheet."
            )
        elif reported_debt > 0 and declared_debt / reported_debt < 0.5:
            triggered = True
            detail = (
                f"Declared debt ₹{declared_debt:.1f}Cr is less than half of "
                f"InstaFinancials reported debt ₹{reported_debt:.1f}Cr."
            )
        else:
            detail = "Declared debt is consistent with InstaFinancials records."
    return ForensicFlag(
        flag_id="F-05",
        name="Debt Understatement",
        severity="HIGH",
        triggered=triggered,
        detail=detail,
        recommendation="Request latest balance sheet. Cross-check all credit facilities.",
        source="InstaFinancials",
    )


def _f06_director_red_flag(tofler_data) -> ForensicFlag:
    return ForensicFlag(
        flag_id="F-06",
        name="Director Red Flag",
        severity="MEDIUM",
        triggered=False,
        detail="Director cross-check requires extended Tofler access. Not implemented in MVP.",
        recommendation="Manually verify directors against MCA defaulter list.",
        source="Tofler API",
    )


def _f07_revenue_concentration(profile, scraped_website) -> ForensicFlag:
    triggered = False
    detail = "Website not available for concentration analysis."
    if scraped_website:
        text = " ".join(v for v in scraped_website.values() if v).lower()
        concentration_signals = ["single client", "major customer", "one customer", "key account"]
        if any(s in text for s in concentration_signals):
            triggered = True
            detail = "Website text suggests significant customer concentration risk."
        else:
            detail = "No customer concentration signals found in website text."
    return ForensicFlag(
        flag_id="F-07",
        name="Revenue Concentration Risk",
        severity="MEDIUM",
        triggered=triggered,
        detail=detail,
        recommendation="Request customer revenue breakdown. Flag if top 1 customer >30% of revenue.",
        source="Website scrape (AI assessment)",
    )


def _f08_age_revenue_mismatch(profile) -> ForensicFlag:
    triggered = False
    detail = "Incorporation year not provided."
    if profile.incorporation_year:
        age = date.today().year - profile.incorporation_year
        if age < 3 and profile.revenue_cr > 50:
            triggered = True
            detail = (
                f"Company is {age} years old but declares revenue ₹{profile.revenue_cr}Cr. "
                f"Exceptional growth warrants verification."
            )
        else:
            detail = f"Company age ({age} years) is consistent with declared revenue."
    return ForensicFlag(
        flag_id="F-08",
        name="Age–Revenue Mismatch",
        severity="MEDIUM",
        triggered=triggered,
        detail=detail,
        recommendation="Request audited financials for all operating years. Verify growth trajectory.",
        source="Profile fields",
    )


def _f09_website_sector_mismatch(profile, scraped_website) -> ForensicFlag:
    return ForensicFlag(
        flag_id="F-09",
        name="Website–Sector Mismatch",
        severity="LOW",
        triggered=False,
        detail="Website sector mismatch check requires LLM classification. Implement in report writer.",
        recommendation="Review whether company description on website matches declared sector.",
        source="Website scrape (AI assessment)",
    )


def _f10_no_web_presence(profile, scraped_website) -> ForensicFlag:
    triggered = False
    detail = "Website URL not provided by founder."
    if profile.company_website:
        if scraped_website:
            total_text = sum(len(v) for v in scraped_website.values() if v)
            if total_text < 200:
                triggered = True
                detail = "Company website returned less than 200 characters. Likely inaccessible or empty."
            else:
                detail = "Company website was reachable and returned usable content."
        else:
            triggered = True
            detail = "Selenium was unable to load company website."
    elif profile.revenue_cr > 25:
        triggered = True
        detail = f"Company declares ₹{profile.revenue_cr}Cr revenue but no website was provided."
    return ForensicFlag(
        flag_id="F-10",
        name="No Web Presence",
        severity="LOW",
        triggered=triggered,
        detail=detail,
        recommendation="Request company website URL. Unusual for a company of this revenue size.",
        source="Selenium scraper",
    )
