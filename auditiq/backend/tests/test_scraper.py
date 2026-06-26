"""
Selenium scraper tests. These require a real Chrome/Chromium binary and
outbound network access, so they're skipped automatically when neither is
available (e.g. minimal CI containers, sandboxed environments). The
no-crash / fail-soft contract is what matters most here — both functions
must return their empty-result shape rather than raising when scraping
fails outright.
"""
import shutil

import pytest

from app.services import selenium_scraper

CHROME_AVAILABLE = bool(
    shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
)


@pytest.mark.skipif(not CHROME_AVAILABLE, reason="no Chrome/Chromium binary available in this environment")
def test_scrape_company_website_real():
    result = selenium_scraper.scrape_company_website("https://www.example.com")
    assert set(result.keys()) == {"homepage_text", "about_text", "products_text"}


def test_scrape_company_website_never_raises_on_garbage_url():
    # No Chrome required to prove this: an unreachable scheme/host should
    # degrade to the empty-string shape, not raise.
    result = selenium_scraper.scrape_company_website("http://this-domain-does-not-exist.invalid")
    assert set(result.keys()) == {"homepage_text", "about_text", "products_text"}


def test_google_search_company_never_raises_without_chrome():
    result = selenium_scraper.google_search_company("Nonexistent Company XYZ", "Nowhere")
    assert isinstance(result, list)
