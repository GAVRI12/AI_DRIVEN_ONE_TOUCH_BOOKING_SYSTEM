import time
import re
import json
from typing import List, Dict, Any
from urllib.parse import quote_plus, urlparse, urljoin

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.common.exceptions import TimeoutException


from langchain_core.tools import tool


# -------------------------- Core Scraper -------------------------- #
class TerminalSearchTool:
    def __init__(self, headless: bool = True, timeout: int = 12, page_wait: float = 0.5):
        self.timeout = timeout
        self.page_wait = page_wait

        opts = ChromeOptions()
        if headless:
            opts.add_argument("--headless=new")
        opts.add_argument("--disable-gpu")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--window-size=1280,1200")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("--disable-blink-features=AutomationControlled")
        opts.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36"
        )

        self.driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=opts
        )
        self.wait = WebDriverWait(self.driver, self.timeout)
        # Default page load timeout to keep navigations bounded
        try:
            self.driver.set_page_load_timeout(max(3, min(15, self.timeout)))
            self.driver.set_script_timeout(max(3, min(15, self.timeout)))
        except Exception:
            pass

    # ---------- Page image scraper (per result URL) ---------- #
    def fetch_images(self, url: str, max_images: int = 3, hard_timeout_s: int = 30):
        """
        Visit a page and extract a few representative image URLs:
        - Open Graph / Twitter card images
        - First <img> elements (excluding data URIs / SVG / 1x1)
        Returns a list of absolute URLs (length <= max_images).
        """
        if not url:
            return []
        import time as _time
        start_ts = _time.monotonic()
        imgs = []
        try:
            # Keep any single-page scrape under hard_timeout_s
            per_nav_timeout = max(4, min(10, hard_timeout_s))
            try:
                self.driver.set_page_load_timeout(per_nav_timeout)
            except Exception:
                pass
            try:
                self.driver.get(url)
            except TimeoutException:
                # Stop loading and continue with whatever HTML we have
                try:
                    self.driver.execute_script("window.stop();")
                except Exception:
                    return []  # bail out quietly if even stopping fails

            # respect overall time budget
            if _time.monotonic() - start_ts > hard_timeout_s:
                return []

            _time.sleep(self.page_wait)
            html = self.driver.page_source
            soup = BeautifulSoup(html, "html.parser")

            def add_img(src):
                if not src or len(imgs) >= max_images:
                    return
                if src.startswith(("data:", "blob:")) or src.lower().endswith(".svg"):
                    return
                abs_url = urljoin(url, src)
                if re.search(r"(1x1|pixel|tracker)", abs_url, re.I):
                    return
                if abs_url not in imgs:
                    imgs.append(abs_url)

            # Meta tags first
            # Only inspect <img> tags (including common lazy-load attrs)
            for img in soup.select("img"):
                # If we’ve spent too long, stop trying to collect more
                if _time.monotonic() - start_ts > hard_timeout_s:
                    break
                src = (
                    img.get("src")
                    or img.get("data-src")
                    or img.get("data-lazy-src")
                    or img.get("data-original")
                    or img.get("data-actualsrc")
                )
                add_img(src)
                if len(imgs) >= max_images:
                    break

        except Exception:
            pass
        return imgs

    # ---------- Selenium scrapers ---------- #
    def search_duckduckgo(self, query: str, num_results: int = 5):
        """Scrape DuckDuckGo SERP with Selenium (no API)."""
        url = f"https://duckduckgo.com/?q={quote_plus(query)}&t=h_&ia=web"
        try:
            self.driver.get(url)
            self.wait.until(
                EC.any_of(
                    EC.presence_of_element_located((By.CSS_SELECTOR, '[data-testid="result"]')),
                    EC.presence_of_element_located((By.CSS_SELECTOR, ".results--main, .react-results--main"))
                )
            )
            time.sleep(0.4)

            soup = BeautifulSoup(self.driver.page_source, "html.parser")

            cards = soup.select('[data-testid="result"]')
            if not cards:
                cards = soup.select("div.result, article.result, article[data-nir]")

            results = []
            for card in cards[:num_results]:
                a = (
                    card.select_one('a[data-testid="result-title-a"]')
                    or card.select_one("a.result__a")
                    or card.select_one("h2 a, h3 a, a")
                )
                title = (a.get_text(strip=True) if a else "") or "No title"
                href = a.get("href") if a and a.has_attr("href") else ""

                desc_elem = (
                    card.select_one('[data-testid="result-snippet"]')
                    or card.select_one(".result__snippet")
                    or card.select_one("p, .snippet")
                )
                desc = desc_elem.get_text(" ", strip=True) if desc_elem else "No description available"

                if href:
                    results.append({"title": title, "url": href, "description": desc})

            if not results:
                return [{"title": "DuckDuckGo: no parseable results", "url": "", "description": ""}]
            return results

        except Exception as e:
            return [{"title": f"Error: DuckDuckGo failed: {e}", "url": "", "description": ""}]

    

    def search_yahoo(self, query: str, num_results: int = 5):
        """Scrape Yahoo SERP with Selenium (dynamic HTML; resilient selectors)."""
        url = f"https://search.yahoo.com/search?p={quote_plus(query)}"
        try:
            self.driver.get(url)
            self.wait.until(
                EC.any_of(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "ol > li div.algo")),
                    EC.presence_of_element_located((By.CSS_SELECTOR, "#web, #results, .compList"))
                )
            )
            time.sleep(0.4)

            soup = BeautifulSoup(self.driver.page_source, "html.parser")

            selectors = [
                "ol.searchCenterMiddle > li div.algo",
                "div#web li div.algo",
                "div.algo",
                "li div.dd, div.dd",
                "[class*='result']",
            ]
            cards = []
            for sel in selectors:
                cards = soup.select(sel)
                if cards:
                    break

            if not cards:
                return [{"title": "No results found - Yahoo HTML structure may have changed", "url": "", "description": ""}]

            results = []
            for card in cards[:num_results]:
                title_elem = card.select_one("h3 a") or card.select_one("a")
                link = title_elem.get("href") if title_elem else ""
                title = title_elem.get_text(strip=True) if title_elem else "No title"

                desc_elem = (
                    card.select_one("p")
                    or card.select_one("[class*='compText'], [class*='desc'], [class*='snippet']")
                )
                desc = desc_elem.get_text(" ", strip=True) if desc_elem else "No description available"

                if link:
                    results.append({"title": title, "url": link, "description": desc})

            if not results:
                return [{"title": "Yahoo: no parseable results", "url": "", "description": ""}]
            return results

        except Exception as e:
            return [{"title": f"Error: Yahoo failed: {e}", "url": "", "description": ""}]

    def search_all(self, query: str, num_results: int = 5, engines=None):
        if engines is None:
            engines = ["DuckDuckGo", "Yahoo"]
        results = {}
        if "DuckDuckGo" in engines:
            results["DuckDuckGo"] = self.search_duckduckgo(query, num_results)
        if "Yahoo" in engines:
            results["Yahoo"] = self.search_yahoo(query, num_results)
        return results

    def close(self):
        try:
            self.driver.quit()
        except Exception:
            pass

    def __del__(self):
        self.close()


# -------------------------- Helpers -------------------------- #
def _domain_from_url(url: str):
    if not url:
        return None
    try:
        return urlparse(url).netloc or None
    except Exception:
        return None


def build_json_payload(
    search_query: str,
    engine_results: Dict[str, Any],
    tool: TerminalSearchTool,
    max_imgs_per_result: int = 1
) -> Dict[str, Any]:
    """
    Build compact JSON from SERP results and fetch up to `max_imgs_per_result`
    image URLs for each result by scraping that result page's <img> tags.
    Returns only: Title, Website (domain), URL, Images found.
    """
    import time as _time
    payload = {"searching_for": search_query, "results": []}
    for engine_name, links in (engine_results or {}).items():
        for link in links or []:
            title = link.get("title") or None
            url = link.get("url") or None
            try:
                # Enforce a hard 30s ceiling per result’s image scrape
                images = tool.fetch_images(url, max_images=max_imgs_per_result, hard_timeout_s=30) if url else []
            except Exception:
                images = []
            payload["results"].append({
                "Title": title,
                "Website": _domain_from_url(url),
                "URL": url,
                "Images found": images
            })
    return payload



# -------------------------- LangChain Tool -------------------------- #
@tool
def search_with_images(
    destinations: List[str],
    interests: List[str],
    num_results: int = 3
) -> str:
    """
    Search DuckDuckGo & Yahoo for combinations of destinations and interests,
    and return compact JSON with up to 1 image per result.

    Args:
        destinations: List of destination keywords (e.g., ["paris", "rome"])
        interests: List of interests (e.g., ["sights", "food"])
        num_results: Max results per engine per query (default 3; clamped to 3)

    Returns:
        JSON string: List[ { "searching_for": str, "results": [ ... ] } ]
    """
    tool_instance = TerminalSearchTool(headless=True)
    all_outputs = []

    try:
        for dest in (destinations or [])[:1]:       # only first destination
            for interest in (interests or [])[:2]:   # at most 2 interests
                query = f"{dest} {interest}".strip()
                n = min(int(num_results or 3), 3)
                engine_results = tool_instance.search_all(query, num_results=n)
                all_outputs.append(
                    build_json_payload(query, engine_results, tool_instance, max_imgs_per_result=1)
                )
    finally:
        tool_instance.close()

    return json.dumps(all_outputs, indent=2, ensure_ascii=False)


# -------------------------- Optional: CLI run -------------------------- #
if __name__ == "__main__":
    # Example manual run
    demo_json = search_with_images.invoke({
        "destinations": ["mumbai"],
        "interests": ["food"],
        "num_results": 5
    })
    print(demo_json)
