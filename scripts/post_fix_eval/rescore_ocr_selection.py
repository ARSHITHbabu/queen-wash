"""Before/after for the OCR candidate-selection change, on FIXED cached engine readings.

The cache (datasets/_cache/<config>.jsonl, written by scripts/eval_dataset.py run) holds every
engine reading of every plate crop (original and low-light pass). This script re-applies the
selection rule to those same readings, so the comparison isolates the selection logic: same
images, same detector boxes, same OCR outputs, same acceptance policy, same labels.

  old = the reading chosen at run time (confidence-first cross-pass rule, pre-fix)
  new = app.vision.ocr_selection.select (agreement/completeness-first rule)

Splits come from eval_dataset.split_of (calibration 40 % / test 60 %, grouped by vehicle).
The selection rule has no tuned parameter; it is reported on both splits, test kept separate.

Usage: python scripts/post_fix_eval/rescore_ocr_selection.py [--config tinylens_small]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_dataset as ev  # noqa: E402

from app.domain import plates  # noqa: E402
from app.vision.ocr_selection import select  # noqa: E402
from app.vision.types import OcrResult  # noqa: E402

OUT = ROOT / "docs" / "evaluation" / "post_fix"


def reselect(read: dict) -> dict:
    engs = read.get("engines") or []
    if not engs:
        return read
    seen: set[str] = set()
    results = []
    for e in engs:
        variant = "original" if e["engine"] not in seen else "enhanced"
        seen.add(e["engine"])
        results.append(OcrResult(text=e["text"], confidence=float(e["confidence"] or 0.0), engine=e["engine"], variant=variant, min_char_confidence=e.get("min_char")))
    sel = select(results)
    b = sel.best
    a = plates.analyse(b.text)
    out = dict(read)
    out.update(raw=b.text, engine=b.engine, canonical=a.canonical, valid=bool(a.is_valid), confident_format=bool(a.is_confident_format), confidence=round(b.confidence, 4), min_char=b.min_char_confidence)
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="tinylens_small")
    a = p.parse_args()
    items = [it for it in ev.load_items() if it["labels"] and it["valid_label"]]  # as eval_dataset report
    raw = {r["id"]: r for r in (json.loads(x) for x in (ev.CACHE / f"{a.config}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip())}
    new = {}
    changed = []
    for k, rec in raw.items():
        if "reads" not in rec:
            new[k] = rec
            continue
        nr = dict(rec)
        nr["reads"] = [reselect(r) if r.get("raw") else r for r in rec["reads"]]
        new[k] = nr
        for o, n in zip(rec["reads"], nr["reads"]):
            if o.get("raw") and (o.get("canonical") or plates.clean(o["raw"])) != (n.get("canonical") or plates.clean(n["raw"])):
                changed.append((k, o.get("canonical") or o["raw"], n.get("canonical") or n["raw"]))
    label_of = {it["id"]: it["labels"][0] for it in items}
    toward = sum(1 for k, o, n in changed if n == label_of.get(k))
    away = sum(1 for k, o, n in changed if o == label_of.get(k))
    report = {"config": a.config, "policy": ev.SHIPPED_POLICY, "reads_changed": len(changed), "changed_to_label": toward, "changed_from_label": away, "splits": {}}
    for split in ("calibration", "test"):
        subset = [it for it in items if it["split"] == split]
        rows = {}
        for name, cache in (("old_selection", raw), ("new_selection", new)):
            m = ev.evaluate(subset, cache, ev.SHIPPED_POLICY)
            rows[name] = {k: v for k, v in m.items() if not k.startswith("_")}
        report["splits"][split] = rows
    report["changed_examples"] = [{"id": k, "old": o, "new": n, "label": label_of.get(k)} for k, o, n in changed][:60]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"ocr_selection_rescore_{a.config}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    for split, rows in report["splits"].items():
        print(split)
        for name, m in rows.items():
            print(f"  {name:14s} n={m['n']} exact={m['exact_any_read']} char={m['mean_char_accuracy']} auto={m['auto_accept_rate']} ({m['auto_accept_correct']}) wrong={m['wrong_accepts']} unverif={m['unverifiable_accepts']} review={m['review_rate']}")
    print("reads changed", len(changed), "to label", toward, "from label", away)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
