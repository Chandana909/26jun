from app.models import CompanyProfile
from app.services.forensic_flags import run_all_flags


def make_profile(**kwargs):
    defaults = dict(
        company_name="TestCo", sector="Retail", revenue_cr=10.0, ebitda_cr=1.5,
        total_debt_cr=0.0, city="Mumbai",
    )
    return CompanyProfile(**{**defaults, **kwargs})


def test_f05_debt_understatement():
    profile = make_profile(total_debt_cr=0.0)
    insta = {"total_debt_cr": 8.0}
    flags = run_all_flags(profile, insta, None, None, None, [])
    f05 = next(f for f in flags if f.flag_id == "F-05")
    assert f05.triggered is True


def test_f05_no_understatement_when_consistent():
    profile = make_profile(total_debt_cr=8.0)
    insta = {"total_debt_cr": 8.0}
    flags = run_all_flags(profile, insta, None, None, None, [])
    f05 = next(f for f in flags if f.flag_id == "F-05")
    assert f05.triggered is False


def test_f08_age_revenue_mismatch():
    profile = make_profile(revenue_cr=80.0, incorporation_year=2024)
    flags = run_all_flags(profile, None, None, None, None, [])
    f08 = next(f for f in flags if f.flag_id == "F-08")
    assert f08.triggered is True


def test_f03_struck_off_entity():
    profile = make_profile()
    tofler = {"status": "Struck Off"}
    flags = run_all_flags(profile, None, None, tofler, None, [])
    f03 = next(f for f in flags if f.flag_id == "F-03")
    assert f03.triggered is True


def test_f10_no_website_high_revenue():
    profile = make_profile(revenue_cr=40.0, company_website=None)
    flags = run_all_flags(profile, None, None, None, None, [])
    f10 = next(f for f in flags if f.flag_id == "F-10")
    assert f10.triggered is True


def test_all_10_flags_always_returned():
    flags = run_all_flags(make_profile(), None, None, None, None, [])
    assert len(flags) == 10
    ids = {f.flag_id for f in flags}
    assert ids == {f"F-{i:02d}" for i in range(1, 11)}
