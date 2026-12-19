"""Write docs/evaluation/vehicle_category_audit/ATTRIBUTION.md from results.json and the sample manifest."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "evaluation" / "vehicle_category_audit"


def main() -> None:
    res = json.loads((OUT / "results.json").read_text(encoding="utf-8"))["items"]
    sample = {Path(x["file"]).name: x for x in json.loads((ROOT / "sample_media/manifest.json").read_text(encoding="utf-8"))["items"]}
    lines = [
        "# Attribution for test images",
        "",
        "All test images come from Wikimedia Commons under the licence shown. The annotated images in",
        "`annotated/` are derivatives (boxes and text drawn on a resized copy); each keeps the licence of its",
        "source image, and CC BY-SA derivatives are shared under the same licence. Internal test fixtures:",
        "the photos show real vehicles and registration numbers, so do not republish them outside the project.",
        "",
        "| Test id | Source page | Author | Licence |",
        "|---|---|---|---|",
    ]
    for it in res:
        if it["id"].startswith("sample:"):
            m = sample.get(Path(it["file"]).name, {})
            src, au, lic = m.get("source_page", ""), m.get("author", ""), m.get("licence", "")
        else:
            src, au, lic = it.get("source", ""), it.get("author", ""), it.get("licence", "")
        lines.append(f"| {it['id']} | {src} | {(au or '').replace('|', '/')[:80]} | {lic} |")
    (OUT / "ATTRIBUTION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
