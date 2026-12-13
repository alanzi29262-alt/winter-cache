"""Weekly refresh of anime3rb catalog. Writes catalog.json to repo root.

Strategy to stay well under ScraperAPI's 5000-credit monthly cap:
  1. Fetch /titles paginated — one request per page yields ~30 titles.
     Stop at MAX_PAGES. This captures the main catalog cheaply.
  2. Do NOT visit per-title pages here. Episode lists get fetched lazily by
     Winter API on first user browse, then cached. New titles appear in the
     catalog by name/slug alone; episodes populate on demand.

Total credits per run: MAX_PAGES (default 20 = 600 titles).
Weekly run = 20 credits × 4 = 80/month. Room for every other usage.
"""

import json
import os
import re
import sys
import time
from html import unescape

import requests

SCRAPER_KEY = os.environ["SCRAPER_API_KEY"]
MAX_PAGES = int(os.environ.get("MAX_PAGES", "20"))
BASE = "https://anime3rb.com"

sa = requests.Session()


def fetch(url: str, retries: int = 2) -> str:
    """Fetch a URL through ScraperAPI. Retries on transient errors."""
    for attempt in range(retries + 1):
        try:
            r = sa.get(
                "https://api.scraperapi.com/",
                params={"api_key": SCRAPER_KEY, "url": url},
                timeout=90,
            )
            r.raise_for_status()
            if "just a moment" in r.text.lower()[:2000]:
                raise RuntimeError("CF challenge leaked through")
            return r.text
        except Exception as e:
            if attempt == retries:
                raise
            print(f"  retry {attempt + 1}: {e}", flush=True)
            time.sleep(3)
    raise RuntimeError("unreachable")


# anime3rb title cards use these patterns.
TITLE_RE = re.compile(
    r'href="/titles/([a-z0-9-]+)"[^>]*>\s*<img[^>]+src="([^"]+)"[^>]+alt="([^"]+)"',
    re.I,
)
# Fallback for cards that put the alt text elsewhere.
TITLE_ALT_RE = re.compile(
    r'href="/titles/([a-z0-9-]+)"[^>]*>\s*(?:<[^>]+>\s*)*?<img[^>]+src="([^"]+)"',
    re.I,
)


def parse_titles(html: str) -> list[dict]:
    seen: dict[str, dict] = {}
    for m in TITLE_RE.finditer(html):
        slug, img, alt = m.group(1), m.group(2), unescape(m.group(3))
        if slug not in seen:
            seen[slug] = {"slug": slug, "name": alt.strip(), "cover": img}
    for m in TITLE_ALT_RE.finditer(html):
        slug, img = m.group(1), m.group(2)
        if slug not in seen:
            seen[slug] = {"slug": slug, "name": slug.replace("-", " "), "cover": img}
    return list(seen.values())


def main() -> int:
    all_titles: dict[str, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        url = f"{BASE}/titles?page={page}"
        print(f"[page {page}/{MAX_PAGES}] {url}", flush=True)
        try:
            html = fetch(url)
        except Exception as e:
            print(f"  FAILED: {e}", flush=True)
            continue
        found = parse_titles(html)
        print(f"  parsed {len(found)} titles", flush=True)
        if not found:
            print(f"  no titles on page {page}, stopping", flush=True)
            break
        for t in found:
            all_titles.setdefault(t["slug"], t)

    catalog = {
        "generated_at": int(time.time()),
        "count": len(all_titles),
        "titles": sorted(all_titles.values(), key=lambda t: t["slug"]),
    }
    out_path = "catalog.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)
    print(f"wrote {out_path} with {catalog['count']} titles", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
