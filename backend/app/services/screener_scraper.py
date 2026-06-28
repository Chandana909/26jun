"""Headless Selenium scraping of screener.in: search box -> company page ->
structured ratio/financial extraction.

This is the only place in the codebase that drives a real browser. Every
public function here is synchronous (Selenium is blocking) and is called
directly from a sync LangGraph node — no asyncio wrapping needed in this
project's graph (see app.agents.graph, which is built with sync node
functions throughout).

Design contract, matching every other data-source module in this codebase
(nse_scraper.py, website_context.py, yfinance_service.py): this module never
raises. Any failure — no Chrome binary available, network block, search box
markup changed, company not listed on screener.in, page layout drifted —
results in a ScreenerScrapeResult with success=False and a human-readable
detail string, never an exception propagating to the caller. Screener.in's
own HTML structure is not a stable public API and can change without notice;
every selector below is intentionally written as "search visible text for a
known label, then read the adjacent number" rather than a brittle CSS class
name, specifically so small markup tweaks on their end don't break this.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

from app.config import SCREENER_BASE_URL, SCREENER_SEARCH_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

_NUMBER_RE = re.compile(r"-?[\d,]*\.?\d+")

# Each entry: (result dict key, list of label substrings to look for, % flag)
_RATIO_LABELS: list[tuple[str, list[str], bool]] = [
    ("market_cap_cr", ["market cap"], False),
    ("current_price", ["current price"], False),
    ("pe_ratio", ["stock p/e", "p/e"], False),
    ("book_value", ["book value"], False),
    ("dividend_yield_pct", ["dividend yield"], True),
    ("roce_pct", ["roce"], True),
    ("roe_pct", ["roe"], True),
    ("face_value", ["face value"], False),
    ("debt_cr", ["debt"], False),
]


def _parse_number(text: str) -> float | None:
    if not text:
        return None
    match = _NUMBER_RE.search(text.replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


@dataclass
class ScreenerScrapeResult:
    success: bool = False
    matched_company_name: str | None = None
    screener_url: str | None = None
    fields: dict = field(default_factory=dict)
    fields_found: list[str] = field(default_factory=list)
    detail: str = ""


def _make_driver():
    """Build a headless Chrome driver. Imports undetected_chromedriver lazily
    so environments without a Chrome binary (CI, plain unit-test runners,
    this sandbox) can still import this module without crashing at import
    time — only calling scrape_company() requires a real browser."""
    import os
    import undetected_chromedriver as uc

    opts = uc.ChromeOptions()
    binary_location = os.environ.get("CHROME_BINARY") or os.environ.get("CHROME_BIN")
    if binary_location:
        opts.binary_location = binary_location
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1366,900")
    return uc.Chrome(options=opts)


def _search_and_open_company_page(driver, query: str) -> tuple[str | None, str | None]:
    """Drives the screener.in homepage search box, returns
    (matched_company_name, company_page_url) or (None, None) if no usable
    match was found. Tries a couple of plausible search-box selectors and a
    couple of ways to read the autocomplete dropdown, since screener.in's
    exact markup is not a documented stable contract."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    wait = WebDriverWait(driver, SCREENER_SEARCH_TIMEOUT_SECONDS)
    driver.get(SCREENER_BASE_URL)

    search_box = None
    for by, selector in (
        (By.CSS_SELECTOR, "input#search"),
        (By.CSS_SELECTOR, "input.search-box"),
        (By.CSS_SELECTOR, "input[placeholder*='Search']"),
        (By.CSS_SELECTOR, "input[type='search']"),
        (By.CSS_SELECTOR, "input[type='text']"),
    ):
        try:
            search_box = wait.until(EC.presence_of_element_located((by, selector)))
            if search_box:
                break
        except Exception:
            continue

    if search_box is None:
        return None, None

    search_box.clear()
    search_box.send_keys(query)

    # Give the autocomplete dropdown time to populate, then look for the
    # first result link pointing at a /company/<id>/ page.
    result_link = None
    for by, selector in (
        (By.CSS_SELECTOR, "a[href*='/company/']"),
        (By.CSS_SELECTOR, "ul.dropdown-menu a"),
        (By.CSS_SELECTOR, "[role='listbox'] a"),
    ):
        try:
            result_link = wait.until(EC.presence_of_element_located((by, selector)))
            if result_link:
                break
        except Exception:
            continue

    if result_link is None:
        return None, None

    matched_name = (result_link.text or "").strip() or None
    href = result_link.get_attribute("href")
    if not href:
        return matched_name, None

    driver.get(href)
    return matched_name, href


def _extract_quick_ratios(driver) -> dict:
    """Reads the top-of-page 'quick ratios' box (Market Cap, P/E, ROCE, etc.)
    by scanning visible text for each known label and pulling the number
    that follows it — robust to class-name churn since it keys off label
    text, not CSS selectors."""
    found: dict = {}
    try:
        body_text = driver.find_element("tag name", "body").text
    except Exception:
        return found

    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    lower_lines = [line.lower() for line in lines]

    for key, labels, _is_pct in _RATIO_LABELS:
        for i, line in enumerate(lower_lines):
            if any(label in line for label in labels):
                # The value is usually on the same line ("Stock P/E 14.5") or
                # within the next couple of lines. Currency-denominated
                # fields (Market Cap, Current Price, Book Value, Face Value)
                # render as three separate lines — label, then a lone "₹"
                # line, then the number — so a lone-symbol line must be
                # skipped rather than treated as "no value found here".
                value = None
                for j in range(i, min(i + 3, len(lines))):
                    value = _parse_number(lines[j])
                    if value is not None:
                        break
                if value is not None:
                    found[key] = value
                break
    return found


def _extract_growth_and_quality(driver) -> dict:
    """Reads the 'Compounded Sales Growth' / 'Compounded Profit Growth'
    mini-tables and the shareholding pattern's Promoters row, all by
    text-label search for the same reason as _extract_quick_ratios.

    The growth mini-tables render as period labels like "10 Years:",
    "5 Years:", "3 Years:" each followed by a percentage — either inline
    ("3 Years: 16%") or on the next line. We specifically target the
    3-year figure rather than "the first number after the section header",
    because the header is immediately followed by a "10 Years:" line whose
    own label text ("10") would otherwise be misread as the growth value.
    """
    found: dict = {}
    try:
        body_text = driver.find_element("tag name", "body").text
    except Exception:
        return found

    lines = [line.strip() for line in body_text.splitlines() if line.strip()]

    def _value_near(label_substr: str, window: int = 4) -> float | None:
        for i, line in enumerate(lines):
            if label_substr.lower() in line.lower():
                for j in range(i, min(i + window, len(lines))):
                    value = _parse_number(lines[j])
                    if value is not None and lines[j].strip() not in ("3", "5", "10"):
                        return value
        return None

    def _growth_value_for_period(header_substr: str, period_substr: str = "3 year", window: int = 8) -> float | None:
        header_idx = None
        for i, line in enumerate(lines):
            if header_substr in line.lower():
                header_idx = i
                break
        if header_idx is None:
            return None

        section = lines[header_idx: header_idx + window]
        for i, line in enumerate(section):
            low = line.lower()
            if period_substr not in low:
                continue
            # Value may be inline ("3 Years: 16%") ...
            tail = low.split(period_substr, 1)[1]
            inline_value = _parse_number(tail)
            if inline_value is not None:
                return inline_value
            # ... or on one of the next couple of lines.
            for j in range(i + 1, min(i + 3, len(section))):
                value = _parse_number(section[j])
                if value is not None:
                    return value
        return None

    sales_growth = _growth_value_for_period("compounded sales growth", "3 year")
    profit_growth = _growth_value_for_period("compounded profit growth", "3 year")
    promoter_holding = _value_near("promoters")
    opm = _value_near("opm")

    if sales_growth is not None:
        found["sales_growth_3y_pct"] = sales_growth
    if profit_growth is not None:
        found["profit_growth_3y_pct"] = profit_growth
    if promoter_holding is not None:
        found["promoter_holding_pct"] = promoter_holding
    if opm is not None:
        found["opm_pct"] = opm

    return found


def _search_company_via_api(query: str) -> tuple[str | None, str] | None:
    try:
        api_url = urljoin(SCREENER_BASE_URL, f"/api/company/search/?q={quote_plus(query)}")
        response = requests.get(api_url, timeout=15)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list) or not data:
            return None
        first = data[0]
        matched_name = (first.get("name") or "").strip() or None
        relative_url = first.get("url")
        if not relative_url:
            return None
        return matched_name, urljoin(SCREENER_BASE_URL, relative_url)
    except Exception as exc:
        logger.debug("Screener.in API search failed for %s: %s", query, exc)
        return None


def _fetch_screener_page_text(url: str) -> str | None:
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        return soup.get_text(separator="\n")
    except Exception as exc:
        logger.warning("Failed to fetch Screener.in page %s: %s", url, exc)
        return None


_WAREHOUSE_ID_RE = re.compile(r'data-warehouse-id="(\d+)"')


def _fetch_warehouse_id(url: str) -> str | None:
    """The peers/quick-ratios AJAX endpoints key off a numeric "warehouse
    id" embedded as a data attribute on the company page's #company-info
    element — distinct from both the ticker slug in the URL and the
    numeric "id" the search API returns. There is no way to derive it
    without loading the company page itself."""
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        match = _WAREHOUSE_ID_RE.search(response.text)
        return match.group(1) if match else None
    except Exception as exc:
        logger.warning("Failed to fetch Screener.in warehouse id from %s: %s", url, exc)
        return None


def _scrape_company_page_by_url(url: str, matched_name: str | None) -> ScreenerScrapeResult:
    page_text = _fetch_screener_page_text(url)
    if not page_text:
        return ScreenerScrapeResult(
            success=False,
            matched_company_name=matched_name,
            screener_url=url,
            detail=f"Failed to load Screener.in page at {url}.",
        )

    fields: dict = {}
    fields.update(_extract_quick_ratios_from_text(page_text))
    fields.update(_extract_growth_and_quality_from_text(page_text))

    if not fields:
        return ScreenerScrapeResult(
            success=False,
            matched_company_name=matched_name,
            screener_url=url,
            detail=(
                "Matched a Screener.in page but could not extract any ratio fields from it "
                "(page layout may have changed)."
            ),
        )

    return ScreenerScrapeResult(
        success=True,
        matched_company_name=matched_name,
        screener_url=url,
        fields=fields,
        fields_found=sorted(fields.keys()),
        detail=f"Matched '{matched_name or url}' on Screener.in and extracted {len(fields)} field(s).",
    )


def _extract_quick_ratios_from_text(body_text: str) -> dict:
    class _TextDriver:
        def __init__(self, text: str):
            self._text = text

        def find_element(self, by, value):
            if by == "tag name" and value == "body":
                return type("_StubElement", (), {"text": self._text})()
            raise ValueError(f"Unsupported selector: {by}={value}")

    return _extract_quick_ratios(_TextDriver(body_text))


def _extract_growth_and_quality_from_text(body_text: str) -> dict:
    class _TextDriver:
        def __init__(self, text: str):
            self._text = text

        def find_element(self, by, value):
            if by == "tag name" and value == "body":
                return type("_StubElement", (), {"text": self._text})()
            raise ValueError(f"Unsupported selector: {by}={value}")

    return _extract_growth_and_quality(_TextDriver(body_text))


def _extract_peer_rows_from_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table[data-page-results], table")
    if table is None:
        return []

    header_cells = table.select("thead th") or table.select("th")
    headers = [cell.get_text(strip=True).lower() for cell in header_cells]
    column_for_index: dict[int, str] = {}
    for idx, header in enumerate(headers):
        for key, aliases in _PEER_TABLE_COLUMN_ALIASES.items():
            if any(alias in header for alias in aliases):
                column_for_index[idx] = key
                break

    if "name" not in column_for_index.values():
        return []

    rows = []
    body_rows = table.select("tbody tr") or table.select("tr")[1:]
    for row in body_rows:
        cells = row.select("td")
        if not cells:
            continue
        record: dict = {}
        for idx, cell in enumerate(cells):
            key = column_for_index.get(idx)
            if not key:
                continue
            if key == "name":
                record["name"] = cell.get_text(strip=True)
                link = cell.select_one("a[href]")
                if link and link["href"]:
                    record["screener_url"] = urljoin(SCREENER_BASE_URL, link["href"])
            else:
                value = _parse_number(cell.get_text())
                if value is not None:
                    record[key] = value
        if record.get("name"):
            rows.append(record)
    return rows


def _annual_section_start(lines: list[str]) -> int:
    """The "Sales" and "Borrowings" row labels are ambiguous on their own —
    they appear verbatim in both the Quarterly Results table and the annual
    Profit & Loss / Balance Sheet tables further down the same page, with
    nothing on the label line itself to tell them apart. Returns the line
    index of the annual "Profit & Loss" section header (the one that comes
    after "Quarterly Results", since "Profit & Loss" alone also appears
    earlier as a plain nav link) so callers can restrict their search to
    annual rows only. Falls back to 0 (search the whole page) if the
    expected section headers aren't found — degrades to the old ambiguous
    behaviour rather than failing outright."""
    quarterly_idx = None
    for i, line in enumerate(lines):
        if line.strip().lower() == "quarterly results":
            quarterly_idx = i
            break

    search_from = quarterly_idx + 1 if quarterly_idx is not None else 0
    for i in range(search_from, len(lines)):
        if lines[i].strip().lower() == "profit & loss":
            return i
    return 0


def _latest_value_for_row_label_lines(
    lines: list[str], label: str, max_scan: int = 12, start_index: int = 0, max_leading_skip: int = 3
) -> float | None:
    for i in range(start_index, len(lines)):
        line = lines[i]
        if line.strip().lower() == label.lower():
            values: list[float] = []
            skipped = 0
            j = i + 1
            while j < len(lines) and len(values) < max_scan:
                value = _parse_number(lines[j])
                if value is None:
                    # A row-expand "+" icon sits between the label and its
                    # first number; skip a bounded number of such leading
                    # filler lines without spending the value budget on
                    # them, but a non-number after numbers have started
                    # means the row (and its year-over-year run) has ended.
                    if values:
                        break
                    skipped += 1
                    if skipped > max_leading_skip:
                        break
                    j += 1
                    continue
                values.append(value)
                j += 1
            if values:
                return values[-1]
    return None


def _extract_financial_rows_from_text(body_text: str) -> dict:
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    annual_start = _annual_section_start(lines)
    sales = _latest_value_for_row_label_lines(lines, "Sales", start_index=annual_start)
    borrowings = _latest_value_for_row_label_lines(lines, "Borrowings", start_index=annual_start)
    found: dict = {}
    if sales is not None:
        found["sales_cr"] = sales
    if borrowings is not None:
        found["debt_cr"] = borrowings
    return found

_PEER_TABLE_COLUMN_ALIASES: dict[str, list[str]] = {
    "name": ["name"],
    "cmp": ["cmp", "current price"],
    "pe_ratio": ["p/e"],
    "market_cap_cr": ["mar cap", "market cap"],
    "dividend_yield_pct": ["div yld"],
    "net_profit_qtr_cr": ["np qtr"],
    "profit_growth_qtr_pct": ["qtr profit var"],
    "sales_qtr_cr": ["sales qtr"],
    "sales_growth_qtr_pct": ["qtr sales var"],
    "roce_pct": ["roce"],
}


def _extract_peer_comparison(driver) -> list[dict]:
    """Reads the company page's own "Peer Comparison" table — the same
    sector/industry peer set screener.in's own algorithm already computed
    for this company — and returns one dict per peer row (name,
    screener_url, plus whatever ratio columns that table happens to show).
    Column order on screener.in isn't a documented contract, so headers are
    matched by text rather than assumed by position, the same philosophy as
    every other extractor in this module."""
    from selenium.webdriver.common.by import By

    table = None
    try:
        section = driver.find_element(By.ID, "peers")
        table = section.find_element(By.TAG_NAME, "table")
    except Exception:
        try:
            for candidate in driver.find_elements(By.TAG_NAME, "table"):
                header_text = (candidate.text or "")[:200].lower()
                if "p/e" in header_text and "roce" in header_text:
                    table = candidate
                    break
        except Exception:
            table = None

    if table is None:
        return []

    try:
        header_cells = table.find_elements(By.TAG_NAME, "th")
        headers = [cell.text.strip().lower() for cell in header_cells]
    except Exception:
        return []

    column_for_index: dict[int, str] = {}
    for idx, header in enumerate(headers):
        for key, aliases in _PEER_TABLE_COLUMN_ALIASES.items():
            if any(alias in header for alias in aliases):
                column_for_index[idx] = key
                break

    if "name" not in column_for_index.values():
        return []

    try:
        body_rows = table.find_elements(By.CSS_SELECTOR, "tbody tr")
        if not body_rows:
            body_rows = table.find_elements(By.TAG_NAME, "tr")[1:]
    except Exception:
        return []

    peers: list[dict] = []
    for row in body_rows:
        try:
            cells = row.find_elements(By.TAG_NAME, "td")
        except Exception:
            continue
        if not cells:
            continue
        record: dict = {}
        for idx, cell in enumerate(cells):
            key = column_for_index.get(idx)
            if not key:
                continue
            if key == "name":
                record["name"] = (cell.text or "").strip()
                try:
                    link = cell.find_element(By.TAG_NAME, "a")
                    href = link.get_attribute("href")
                    if href:
                        record["screener_url"] = href
                except Exception:
                    pass
            else:
                value = _parse_number(cell.text)
                if value is not None:
                    record[key] = value
        if record.get("name"):
            peers.append(record)
    return peers


def _latest_value_for_row_label(
    lines: list[str], label: str, max_scan: int = 12, start_index: int = 0, max_leading_skip: int = 3
) -> float | None:
    """Reads an annual-table row rendered as the label on its own line
    followed by one numeric cell per year, oldest first:
        Sales
        120
        145
        162
        189
        210
    Returns the LAST number in that consecutive run — the most recent year.
    Exact-matches the label text (not a substring) specifically to avoid
    colliding with similarly-worded columns elsewhere on the same page, e.g.
    "Sales Qtr" inside the peer-comparison table. The exact label "Sales"
    also appears verbatim in the Quarterly Results table above the annual
    one, with nothing on the label line to distinguish them — callers must
    pass start_index (see _annual_section_start) to skip past it. A
    row-expand "+" icon sits between the label and its first number; such
    leading filler lines are skipped (up to max_leading_skip) without
    spending the max_scan value budget, so the true latest-year figure
    isn't dropped off the end of the scan window. A non-number is only
    treated as the end of the row once numbers have actually started."""
    for i in range(start_index, len(lines)):
        line = lines[i]
        if line.strip().lower() == label.lower():
            values: list[float] = []
            skipped = 0
            j = i + 1
            while j < len(lines) and len(values) < max_scan:
                value = _parse_number(lines[j])
                if value is None:
                    if values:
                        break
                    skipped += 1
                    if skipped > max_leading_skip:
                        break
                    j += 1
                    continue
                values.append(value)
                j += 1
            if values:
                return values[-1]
    return None


def _extract_financial_rows(driver) -> dict:
    """Reads the latest-year "Sales" and "Borrowings" rows from the annual
    Profit & Loss / Balance Sheet tables, used together with OPM% (from
    _extract_growth_and_quality) to derive a peer's own EV/EBITDA and
    EV/Revenue multiples purely from screener.in data."""
    found: dict = {}
    try:
        body_text = driver.find_element("tag name", "body").text
    except Exception:
        return found
    lines = [line.strip() for line in body_text.splitlines() if line.strip()]
    annual_start = _annual_section_start(lines)

    sales = _latest_value_for_row_label(lines, "Sales", start_index=annual_start)
    borrowings = _latest_value_for_row_label(lines, "Borrowings", start_index=annual_start)
    if sales is not None:
        found["sales_cr"] = sales
    if borrowings is not None:
        found["debt_cr"] = borrowings
    return found


@dataclass
class ScreenerPeerSetResult:
    success: bool = False
    target_matched_name: str | None = None
    target_url: str | None = None
    peers: list[dict] = field(default_factory=list)
    detail: str = ""


def scrape_peer_set(query: str, max_peers: int = 6) -> ScreenerPeerSetResult:
    """Scrapes the target company's own "Peer Comparison" table on
    screener.in — the same sector/industry peer set screener.in itself
    computes — then visits each peer's own page to pull sales, OPM%, and
    borrowings so EV/EBITDA and EV/Revenue can be derived purely from
    screener.in data. No LLM suggestion and no yfinance call is involved in
    this path. Always returns a result object; never raises. A peer that
    can't be fully enriched is still returned with whatever the comparison
    table itself had (market cap, P/E, ROCE) — compute_valuation already
    skips peers missing ev_ebitda/ev_revenue, so partial data degrades
    gracefully rather than failing the whole run."""
    query = (query or "").strip()
    if not query:
        return ScreenerPeerSetResult(success=False, detail="No company name provided to search for.")

    driver = None
    search_result = _search_company_via_api(query)
    if search_result is None:
        return ScreenerPeerSetResult(
            success=False,
            detail=f"No Screener.in company page could be matched for '{query}' via API search.",
        )

    matched_name, url = search_result
    warehouse_id = _fetch_warehouse_id(url)

    peers_html = None
    if warehouse_id:
        try:
            peers_url = urljoin(SCREENER_BASE_URL, f"/api/company/{warehouse_id}/peers/")
            response = requests.get(peers_url, timeout=20)
            response.raise_for_status()
            peers_html = response.text
        except Exception as exc:
            logger.warning("Failed to load Screener.in peer table for %s: %s", query, exc)

    if not peers_html:
        return ScreenerPeerSetResult(
            success=False,
            target_matched_name=matched_name,
            target_url=url,
            detail=(
                f"Matched a Screener.in page for '{query}', but could not load its peer-comparison table "
                "for parsing."
            ),
        )

    peer_rows = _extract_peer_rows_from_html(peers_html)
    if not peer_rows:
        return ScreenerPeerSetResult(
            success=False,
            target_matched_name=matched_name,
            target_url=url,
            detail=(
                "Matched a Screener.in page but found no peer rows in its peer-comparison table "
                "(or the table layout has changed)."
            ),
        )

    peer_rows.sort(key=lambda r: r.get("market_cap_cr") or 0.0, reverse=True)
    selected_rows = peer_rows[:max_peers]

    enriched: list[dict] = []
    for row in selected_rows:
        record = dict(row)
        peer_url = row.get("screener_url")
        if peer_url:
            page_text = _fetch_screener_page_text(peer_url)
            if page_text:
                record.update(_extract_quick_ratios_from_text(page_text))
                record.update(_extract_growth_and_quality_from_text(page_text))
                record.update(_extract_financial_rows_from_text(page_text))
        enriched.append(record)

    n_enriched = sum(1 for r in enriched if r.get("sales_cr") is not None)
    return ScreenerPeerSetResult(
        success=True,
        target_matched_name=matched_name,
        target_url=url,
        peers=enriched,
        detail=(
            f"Read {len(peer_rows)} row(s) from '{matched_name or query}'s Screener.in peer-comparison "
            f"table; visited {len(selected_rows)} peer page(s) and fully enriched {n_enriched} of them "
            "with sales/OPM/borrowings data."
        ),
    )


def scrape_company(query: str) -> ScreenerScrapeResult:
    """Search screener.in for `query` and collect ratio/financial fields.

    This function prefers a fast JSON search API path for the search step,
    then falls back to browser automation only for page-content scraping when
    necessary. The result object is always returned; the method never raises.
    """
    query = (query or "").strip()
    if not query:
        return ScreenerScrapeResult(success=False, detail="No company name provided to search for.")

    search_result = _search_company_via_api(query)
    if search_result is None:
        # Browser path only if the API search isn't available or fails.
        driver = None
        try:
            driver = _make_driver()
        except Exception as exc:
            logger.warning("Could not start headless Chrome for Screener.in scrape: %s", exc)
            return ScreenerScrapeResult(
                success=False,
                detail=f"Headless browser unavailable in this environment ({exc}); Screener.in data skipped.",
            )

        try:
            matched_name, url = _search_and_open_company_page(driver, query)
        except Exception as exc:
            logger.warning("Screener.in browser search failed for %s: %s", query, exc)
            return ScreenerScrapeResult(success=False, detail=f"Browser search failed: {exc}")

        finally:
            try:
                if driver is not None:
                    driver.quit()
            except Exception:
                pass

        if not url:
            return ScreenerScrapeResult(
                success=False,
                matched_company_name=matched_name,
                detail=f"No Screener.in company page could be matched for '{query}'.",
            )
    else:
        matched_name, url = search_result

    return _scrape_company_page_by_url(url, matched_name)
