"""
Headless Selenium + undetected-chromedriver scraping. This is the ONLY
scraping mechanism used anywhere in Deloitte — no `requests`-based scraping
is permitted. Every public function here is synchronous (Selenium is
blocking); callers MUST wrap calls with asyncio.to_thread(...).
"""
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

TEXT_CAP = 4000  # max chars per page kept, to bound LLM context size


def _make_driver():
    """
    Build a headless Chrome driver. Imports undetected_chromedriver lazily
    so environments without a Chrome binary (e.g. plain unit-test runners)
    can still import this module without crashing.
    """
    import undetected_chromedriver as uc

    opts = uc.ChromeOptions()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1280,800")
    return uc.Chrome(options=opts)


def scrape_company_website(url: str) -> dict:
    """
    Scrape company homepage + common sub-pages (about, products/services).
    Returns {homepage_text, about_text, products_text}. Returns empty
    strings on any failure — never raises, so this is safe to call from
    data_fetch_node without a surrounding try/except at the call site
    (though the node still wraps it defensively as a matter of policy).
    """
    result = {"homepage_text": "", "about_text": "", "products_text": ""}
    driver = None
    try:
        driver = _make_driver()

        driver.get(url)
        WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        result["homepage_text"] = driver.find_element(By.TAG_NAME, "body").text[:TEXT_CAP]

        base = url.rstrip("/")

        for path in ["/about", "/about-us", "/company", "/who-we-are"]:
            try:
                driver.get(base + path)
                WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
                result["about_text"] = driver.find_element(By.TAG_NAME, "body").text[:TEXT_CAP]
                break
            except Exception:
                continue

        for path in ["/products", "/services", "/solutions", "/what-we-do"]:
            try:
                driver.get(base + path)
                WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
                result["products_text"] = driver.find_element(By.TAG_NAME, "body").text[:TEXT_CAP]
                break
            except Exception:
                continue

    except Exception:
        pass  # Return whatever was collected so far.
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass

    return result


def google_search_company(company_name: str, city: str) -> list[str]:
    """
    Search Google for recent news, press mentions, and funding info.
    Returns a list of result snippets. Returns [] on failure.
    """
    query = f"{company_name} {city} India revenue funding"
    snippets: list[str] = []
    driver = None
    try:
        driver = _make_driver()
        driver.get(f"https://www.google.com/search?q={query.replace(' ', '+')}")
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        elements = driver.find_elements(By.CSS_SELECTOR, "div.BNeawe")
        snippets = [e.text for e in elements[:6] if e.text.strip()]
    except Exception:
        pass
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
    return snippets
