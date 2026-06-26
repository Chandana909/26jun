"""
Full peer discovery pipeline: LLM anchor suggestion -> yfinance sector/industry
universe expansion -> live metadata collection -> deterministic similarity
scoring. The LLM only ever produces a shortlist of company NAMES (step 1).
Every multiple, ratio, and ranking after that is pure deterministic Python.
"""
import asyncio
import json
import math

import yfinance as yf
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.agents.llm_client import chat
from app.agents.prompts import ANCHOR_GENERATION_SYSTEM
from app.models import CompanyProfile, PeerData
from app.services import yfinance_service as yfs


async def run_peer_discovery(
    profile: CompanyProfile,
    website_context: str = "",
    error_log: list[str] | None = None,
) -> tuple[list[str], list[str], list[PeerData]]:
    """
    Full peer discovery pipeline.
    Returns: (anchor_companies, candidate_universe_tickers, top_5_peers)
    Never raises — failures degrade to smaller universes and are recorded
    in error_log if one is supplied.
    """
    log = error_log if error_log is not None else []

    anchors = await _generate_anchors(profile, website_context, log)
    universe = await _expand_universe(anchors, log)

    if len(universe) < 5:
        for name in anchors:
            ticker = await asyncio.to_thread(yfs.resolve_ticker, name)
            if ticker and ticker not in universe:
                universe.append(ticker)

    candidates = await _collect_metadata(universe)
    scored = _score_candidates(profile, candidates, website_context)

    top_5 = scored[:5]
    return anchors, universe, top_5


async def _generate_anchors(
    profile: CompanyProfile,
    website_context: str,
    log: list[str],
) -> list[str]:
    profile_summary = (
        f"Company: {profile.company_name}\n"
        f"Sector: {profile.sector}\n"
        f"Sub-sector: {profile.sub_sector or 'not specified'}\n"
        f"Revenue: ₹{profile.revenue_cr} Cr\n"
        f"EBITDA margin: {profile.ebitda_margin}%\n"
        f"City: {profile.city}\n"
        f"Business model: {profile.business_model or 'not specified'}\n"
        f"Description: {profile.product_service_desc or 'not provided'}\n"
        f"Competitors mentioned: {', '.join(profile.competitors) or 'none'}"
    )
    prompt = ANCHOR_GENERATION_SYSTEM.format(
        profile_summary=profile_summary,
        website_context=website_context[:800] if website_context else "not provided",
    )
    try:
        raw = await chat(
            system=prompt,
            messages=[{"role": "user", "content": "Generate anchor companies."}],
            max_tokens=256,
            temperature=0.2,
        )
        anchors = json.loads(raw)
        if isinstance(anchors, list):
            return [str(a) for a in anchors[:5]]
    except Exception as e:
        log.append(f"anchor_generation_failed: {e}")

    if profile.competitors:
        return profile.competitors[:5]
    return []


async def _expand_universe(anchors: list[str], log: list[str]) -> list[str]:
    universe: list[str] = []
    for name in anchors:
        ticker = await asyncio.to_thread(yfs.resolve_ticker, name)
        if not ticker:
            continue
        try:
            sector_key, industry_key = await asyncio.to_thread(
                yfs.get_ticker_sector_industry_keys, ticker
            )
            tickers = await asyncio.to_thread(
                yfs.get_sector_industry_tickers, sector_key, industry_key
            )
            universe += tickers
        except Exception as e:
            log.append(f"universe_expansion_failed for {ticker}: {e}")
            universe.append(ticker)

    seen: set[str] = set()
    result: list[str] = []
    for t in universe:
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result


async def _collect_metadata(universe: list[str]) -> list[PeerData]:
    """Pull metadata for all candidates concurrently. Skip failed tickers."""
    tasks = [asyncio.to_thread(yfs.get_peer_metadata, ticker) for ticker in universe]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return [r for r in results if isinstance(r, PeerData)]


def _score_candidates(
    profile: CompanyProfile,
    candidates: list[PeerData],
    website_context: str,
) -> list[PeerData]:
    """
    Deterministic weighted scoring.
    Weights: industry 40% | revenue 20% | ebitda_margin 10%
             geography 10% | description 20%
    Returns candidates sorted by similarity_score descending.
    """
    if not candidates:
        return []

    target_desc = " ".join(
        filter(
            None,
            [
                profile.company_name,
                profile.sector,
                profile.sub_sector,
                profile.product_service_desc,
                " ".join(profile.keywords),
                website_context[:500] if website_context else "",
            ],
        )
    )
    corpus = [target_desc] + [c.business_summary or "" for c in candidates]
    try:
        vec = TfidfVectorizer(stop_words="english", max_features=500)
        tfidf = vec.fit_transform(corpus)
        desc_sims = cosine_similarity(tfidf[0:1], tfidf[1:]).flatten()
    except Exception:
        desc_sims = [0.0] * len(candidates)

    for i, c in enumerate(candidates):
        industry_score = (
            1.0
            if (c.industry and profile.industry and c.industry.lower() == profile.industry.lower())
            else 0.5
            if (c.sector and profile.sector and c.sector.lower() == profile.sector.lower())
            else 0.0
        )

        if c.revenue_cr and profile.revenue_cr:
            log_dist = abs(math.log1p(profile.revenue_cr) - math.log1p(c.revenue_cr))
            rev_score = 1.0 / (1.0 + log_dist)
        else:
            rev_score = 0.0

        if c.ebitda_margin is not None:
            peer_margin = c.ebitda_margin * 100 if c.ebitda_margin < 1 else c.ebitda_margin
            margin_diff = abs(profile.ebitda_margin - peer_margin) / 100
            margin_score = max(0.0, 1.0 - margin_diff)
        else:
            margin_score = 0.0

        if c.country and c.country.lower() in ("india", "in"):
            geo_score = 1.0
        elif c.country:
            geo_score = 0.2
        else:
            geo_score = 0.5

        desc_score = float(desc_sims[i]) if i < len(desc_sims) else 0.0

        final = (
            0.40 * industry_score
            + 0.20 * rev_score
            + 0.10 * margin_score
            + 0.10 * geo_score
            + 0.20 * desc_score
        )
        c.similarity_score = round(final, 4)
        c.similarity_rationale = (
            f"Industry={industry_score:.2f} Revenue={rev_score:.2f} "
            f"Margin={margin_score:.2f} Geo={geo_score:.2f} Desc={desc_score:.2f}"
        )

    return sorted(candidates, key=lambda c: c.similarity_score, reverse=True)
