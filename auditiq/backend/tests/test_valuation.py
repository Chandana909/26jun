import pytest

from app.models import CompanyProfile, PeerData
from app.services.valuation import _discount_rate, _quantile, compute_valuation


def make_profile(**kwargs):
    defaults = dict(
        company_name="TestCo",
        sector="Manufacturing",
        revenue_cr=18.0,
        ebitda_cr=2.8,
        total_debt_cr=0.0,
        city="Surat",
    )
    return CompanyProfile(**{**defaults, **kwargs})


def make_peer(ticker, ev_ebitda=7.0, ev_revenue=1.2, ebitda_margin=0.14, revenue_cr=20.0, is_private=False):
    return PeerData(
        ticker=ticker,
        company_name=ticker,
        ev_ebitda=ev_ebitda,
        ev_revenue=ev_revenue,
        ebitda_margin=ebitda_margin,
        revenue_cr=revenue_cr,
        country="India",
        is_private=is_private,
    )


def test_ev_ebitda_primary():
    profile = make_profile()
    peers = [make_peer("A", ev_ebitda=7.0), make_peer("B", ev_ebitda=8.0), make_peer("C", ev_ebitda=6.0)]
    result = compute_valuation(profile, peers, [], 30)
    assert result.primary_method == "EV/EBITDA"
    expected_mid = round(19.6 * 0.75, 2)  # median 7.0 * ebitda 2.8 = 19.6 EV; 25% discount
    assert abs(result.equity_value_mid_cr - expected_mid) < 0.1


def test_ev_revenue_fallback():
    profile = make_profile()
    peers = [make_peer("A", ev_ebitda=None, ev_revenue=1.5), make_peer("B", ev_ebitda=None, ev_revenue=1.2)]
    result = compute_valuation(profile, peers, [], 10)
    assert result.primary_method == "EV/Revenue"


def test_private_discount_bands():
    assert _discount_rate(5) == 0.30
    assert _discount_rate(20) == 0.25
    assert _discount_rate(75) == 0.20


def test_no_peers_raises():
    profile = make_profile()
    with pytest.raises(ValueError):
        compute_valuation(profile, [], [], 0)


def test_quantile():
    data = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert _quantile(data, 0.25) == 2.0
    assert _quantile(data, 0.75) == 4.0


def test_blended_private_peers():
    profile = make_profile()
    peers = [
        make_peer("A", ev_ebitda=10.0),
        make_peer("B", ev_ebitda=10.0),
        make_peer("P1", ev_ebitda=4.0, is_private=True),
    ]
    result = compute_valuation(profile, peers, [], 12)
    assert result.blended is True


def test_equity_bridge_with_debt_and_cash():
    profile = make_profile(total_debt_cr=5.0, cash_cr=2.0)
    peers = [make_peer("A", ev_ebitda=7.0), make_peer("B", ev_ebitda=7.0)]
    result = compute_valuation(profile, peers, [], 10)
    # EV mid = 7.0 * 2.8 = 19.6; equity = 19.6 - 5 + 2 = 16.6; *0.75 disc
    expected = round(16.6 * 0.75, 2)
    assert abs(result.equity_value_mid_cr - expected) < 0.1
