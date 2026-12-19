"""Fetch openly licensed candidate photos of buses, lorries/trucks and other vehicle categories
from Wikimedia Commons for the vehicle-category capability audit.

* Only files whose Commons licence is CC0, Public domain, CC BY or CC BY-SA are kept.
* Downloads the 1600 px thumbnail (or the original if narrower) into
  datasets/vehicle_categories/candidates/<query-slug>/ (gitignored; datasets/ is not committed).
* Writes candidates.jsonl with source page, author, licence and the query used.
* Labels are NOT produced here: plates are transcribed by eye afterwards into
  datasets/vehicle_categories/manifest.json, and images whose plate cannot be read by a person
  are marked as such rather than guessed.

Usage: backend/.venv/Scripts/python.exe scripts/capability_audit/fetch_category_media.py
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "datasets" / "vehicle_categories" / "candidates"
API = "https://commons.wikimedia.org/w/api.php"
UA = "QueenWashTestMediaFetcher/1.0 (local development test fixtures)"
OK_LICENCE = re.compile(r"^(CC0|Public domain|PD|CC BY(-SA)? \d\.\d|CC BY(-SA)? \d\.\d [A-Za-z]+)", re.I)

QUERIES = {
    "bus": ["KSRTC bus Kerala", "private bus Kerala", "bus Tamil Nadu TNSTC", "Ashok Leyland bus India", "school bus India", "bus registration plate India"],
    "lorry": ["lorry Kerala", "Tata truck India", "Ashok Leyland truck", "tipper lorry India", "goods carrier truck India", "truck number plate India"],
    "mini_truck": ["Tata Ace India", "mini truck India"],
}


def get(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode(params | {"format": "json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("  retry", attempt, e)
            time.sleep(5 * (attempt + 1))
    return {}


def search(q: str, n: int = 12) -> list[str]:
    d = get({"action": "query", "list": "search", "srsearch": f"{q} filetype:bitmap", "srnamespace": 6, "srlimit": n})
    return [x["title"] for x in d.get("query", {}).get("search", [])]


def info(titles: list[str]) -> list[dict]:
    if not titles:
        return []
    d = get({"action": "query", "titles": "|".join(titles), "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1600})
    out = []
    for p in d.get("query", {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [None])[0]
        if not ii or ii.get("mime") not in ("image/jpeg", "image/png"):
            continue
        md = ii.get("extmetadata", {})
        lic = (md.get("LicenseShortName", {}) or {}).get("value", "")
        artist = re.sub("<[^>]+>", "", (md.get("Artist", {}) or {}).get("value", "")).strip()
        out.append({"title": p["title"], "licence": lic, "author": artist, "source_page": ii.get("descriptionurl"), "url": ii.get("thumburl") or ii.get("url"), "width": ii.get("width"), "height": ii.get("height")})
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    rows = []
    for cat, qs in QUERIES.items():
        for q in qs:
            titles = [t for t in search(q) if t not in seen]
            seen.update(titles)
            for it in info(titles):
                if not OK_LICENCE.match(it["licence"] or ""):
                    print("  skip licence", it["licence"], it["title"][:60])
                    continue
                if (it["width"] or 0) < 640:
                    continue
                slug = re.sub(r"[^a-z0-9]+", "_", it["title"].lower().removeprefix("file:"))[:70].strip("_")
                ext = ".png" if it["url"].lower().endswith(".png") else ".jpg"
                dest = OUT / cat / (slug + ext)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    try:
                        with urllib.request.urlopen(urllib.request.Request(it["url"], headers={"User-Agent": UA}), timeout=60) as r:
                            dest.write_bytes(r.read())
                    except Exception as e:  # noqa: BLE001
                        print("  download failed", it["title"][:60], e)
                        continue
                    time.sleep(1.0)
                rows.append(it | {"category_query": cat, "query": q, "file": str(dest.relative_to(ROOT)).replace("\\", "/")})
                print(f"  {cat:10s} {it['licence']:14s} {dest.name}")
    (OUT.parent / "candidates.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    print(len(rows), "candidates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
