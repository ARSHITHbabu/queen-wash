"""Download the openly licensed test media listed in sample_media/manifest.json.

Every file comes from Wikimedia Commons with a verified licence (CC0 / CC BY /
CC BY-SA / public domain). Attribution is kept in the manifest and in
docs/DATASETS.md. Images are downscaled to at most 2560 px on the long side
(Wikimedia 1920 px thumbnails; a modification, noted as required by the CC licences). The ground-truth plate
text was transcribed by eye from the photos and should be treated as such.

Usage:  python scripts/fetch_sample_media.py [--force]
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "sample_media"
MANIFEST = MEDIA / "manifest.json"
UA = "QueenWashTestMediaFetcher/1.0 (local development test fixtures)"
MAX_SIDE = 2560
THUMB_WIDTH = 1920  # a standard Wikimedia thumbnail step


def thumb_url(url: str, width: int = THUMB_WIDTH) -> str | None:
    """Wikimedia asks automated clients to use standard thumbnail sizes instead of originals."""
    marker = "/wikipedia/commons/"
    if marker not in url:
        return None
    head, path = url.split(marker, 1)
    name = path.rsplit("/", 1)[-1]
    return f"{head}{marker}thumb/{path}/{width}px-{name}"


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as fh:
                while chunk := r.read(1 << 20):
                    fh.write(chunk)
            return
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 4:
                raise
            wait = int(e.headers.get("Retry-After") or 0) or 20 * (attempt + 1)
            print(f"  rate limited; waiting {wait}s")
            time.sleep(wait)


def shrink(path: Path) -> None:
    try:
        import cv2
    except ImportError:
        return
    img = cv2.imread(str(path))
    if img is None:
        return
    h, w = img.shape[:2]
    scale = MAX_SIDE / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 92])


def main() -> int:
    force = "--force" in sys.argv
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ok = failed = 0
    for item in manifest["items"]:
        dest = MEDIA / item["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and not force:
            ok += 1
            continue
        print(f"Downloading {item['file']} ...")
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            thumb = thumb_url(item["download_url"]) if item["kind"] == "image" else None
            try:
                if not thumb:
                    raise FileNotFoundError
                download(thumb, tmp)
            except (urllib.error.HTTPError, FileNotFoundError) as e:
                if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                    raise
                download(item["download_url"], tmp)  # file narrower than the thumbnail size
            tmp.replace(dest)
            if item["kind"] == "image":
                shrink(dest)
            ok += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            tmp.unlink(missing_ok=True)
            print(f"  FAILED: {e}")
        time.sleep(4.0)  # be polite to Wikimedia
    print(f"done: {ok} available, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
