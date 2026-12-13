"""Weekly refresh of anime3rb catalog. Writes catalog.json to repo root.

Strategy to stay well under ScraperAPI's 5000-credit monthly cap:
  1. Fetch /titles/list?page=N — 20 titles per page.
  2. Stop at MAX_PAGES. Default 25 pages = 500 titles.
  3. Do NOT visit per-title pages here. Episode lists get fetched lazily by
     Winter API on first user browse, then cached in memory.
"""

import json
import os
import re
import sys
import time
from html import unescape

import requests

SCRAPER_KEY = os.environ["SCRAPER_API_KEY"]
MAX_PAGES = int(os.environ.get("MAX_PAGES", "25"))
BASE = "https://anime3rb.com"

sa = requests.Session()


def fetch(url: str, retries: int = 2) -> str:
    for attempt in range(retries + 1):
        try:
            r = sa.get(
                "https://api.scraperapi.com/",
                params={"api_key": SCRAPER_KEY, "url": url},
                timeout=90,
            )
            r.raise_for_status()
            if "just a moment" in r.text.lower()[:2000]:
                raise RuntimeError("CF challenge leaked")
            return r.text
        except Exception as e:
            if attempt == retries:
                raise
            print(f"  retry {attempt + 1}: {e}", flush=True)
            time.sleep(3)
    raise RuntimeError("unreachable")


# anime3rb card block: <div class="title-card" data-title="SLUG"...
# followed within the next ~2 KB by: <img src="COVER" alt="بوستر NAME"
#                                     <h2 class="title-name"...>NAME</h2>
CARD_RE = re.compile(
    r'<div class="title-card" data-title="([a-z0-9-]+)"'
    r'(?P<body>.{0,2500}?)'
    r'<h2[^>]*class="title-name"[^>]*>(?P<name>[^<]+)</h2>',
    re.S,
)
IMG_RE = re.compile(r'<img[^>]+src="(https://images\.anime3rb\.com/[^"]+)"', re.I)


def parse_titles(html: str) -> list[dict]:
    out = []
    for m in CARD_RE.finditer(html):
        slug = m.group(1)
        name = unescape(m.group("name")).strip()
        body = m.group("body")
        img_m = IMG_RE.search(body)
        cover = img_m.group(1) if img_m else ""
        out.append({"slug": slug, "name": name, "cover": cover})
    return out


def main() -> int:
    all_titles: dict[str, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        url = f"{BASE}/titles/list?page={page}"
        print(f"[page {page}/{MAX_PAGES}] {url}", flush=True)
        try:
            html = fetch(url)
        except Exception as e:
            print(f"  FAILED: {e}", flush=True)
            continue
        found = parse_titles(html)
        new = [t for t in found if t["slug"] not in all_titles]
        print(f"  parsed {len(found)} ({len(new)} new)", flush=True)
        for t in found:
            all_titles.setdefault(t["slug"], t)
        if not found:
            print("  empty page; stopping", flush=True)
            break

    catalog = {
        "generated_at": int(time.time()),
        "count": len(all_titles),
        "titles": sorted(all_titles.values(), key=lambda t: t["slug"]),
    }
    with open("catalog.json", "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)
    print(f"wrote catalog.json with {catalog['count']} titles", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
