from app.models import CompanyProfile, PeerData
from app.services.peer_discovery import _score_candidates


def test_scoring_prefers_same_industry():
    profile = CompanyProfile(
        company_name="TestCo",
        sector="Technology",
        industry="Software—Application",
        revenue_cr=10.0,
        ebitda_cr=2.0,
        total_debt_cr=0.0,
        city="Bangalore",
    )
    match = PeerData(
        ticker="A",
        company_name="A",
        industry="Software—Application",
        sector="Technology",
        revenue_cr=12.0,
        ebitda_margin=0.20,
        country="India",
    )
    nomatch = PeerData(
        ticker="B",
        company_name="B",
        industry="Steel",
        sector="Manufacturing",
        revenue_cr=12.0,
        ebitda_margin=0.20,
        country="India",
    )
    scored = _score_candidates(profile, [match, nomatch], "")
    assert scored[0].ticker == "A"


def test_scoring_handles_missing_fields():
    profile = CompanyProfile(
        company_name="TestCo",
        sector="Retail",
        revenue_cr=5.0,
        ebitda_cr=0.5,
        total_debt_cr=0.0,
        city="Delhi",
    )
    peer = PeerData(ticker="X", company_name="X")
    result = _score_candidates(profile, [peer], "")
    assert result[0].similarity_score >= 0.0


def test_scoring_empty_candidates_returns_empty():
    profile = CompanyProfile(
        company_name="TestCo",
        sector="Retail",
        revenue_cr=5.0,
        ebitda_cr=0.5,
        total_debt_cr=0.0,
        city="Delhi",
    )
    assert _score_candidates(profile, [], "") == []


def test_scoring_prefers_closer_revenue():
    profile = CompanyProfile(
        company_name="TestCo",
        sector="Retail",
        revenue_cr=20.0,
        ebitda_cr=2.0,
        total_debt_cr=0.0,
        city="Delhi",
    )
    close = PeerData(ticker="C", company_name="C", sector="Retail", revenue_cr=22.0, country="India")
    far = PeerData(ticker="F", company_name="F", sector="Retail", revenue_cr=5000.0, country="India")
    scored = _score_candidates(profile, [close, far], "")
    assert scored[0].ticker == "C"
