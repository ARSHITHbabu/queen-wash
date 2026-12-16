"""Download the pretrained models used by the local ANPR pipeline into ./models.

Models (see docs/MODEL_SELECTION.md and docs/LICENCES.md):
  vehicle/yolox_s.onnx, yolox_tiny.onnx  Megvii YOLOX, Apache-2.0 (official ONNX release assets)
  plate_detector/<name>/                  open-image-models YOLOv9 plate detector (weights licence UNCLEAR)
  plate_detector/tinylens-*/              tinylens D-FINE plate detectors, Apache-2.0 (HF commit-pinned)
  ocr/fast_plate_ocr/<name>/              fast-plate-ocr CCT global model, MIT
  (bundled)                               RapidOCR PP-OCRv6 det/rec ONNX, Apache-2.0 (shipped inside the rapidocr wheel)

Usage (from the project root):
  backend/.venv/Scripts/python scripts/download_models.py   (Windows)
  backend/.venv/bin/python scripts/download_models.py       (Linux/macOS)
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
MODELS = ROOT / "models"

YOLOX = {
    "yolox_s.onnx": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx",
    "yolox_tiny.onnx": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx",
}
# Licence UNCLEAR (GPL-derived training, undisclosed data): downloaded only with --include-unlicensed,
# for evaluation/comparison. Never shipped by default (docs/COMMERCIAL_LICENSING_AUDIT.md).
UNLICENSED_PLATE_DETECTORS = ["yolo-v9-t-640-license-plate-end2end", "yolo-v9-t-384-license-plate-end2end"]
OCR_MODELS = ["cct-s-v2-global-model"]
# Apache-2.0 plate detectors (D-FINE fine-tuned on Open Images), pinned to the evaluated HF commits.
TINYLENS = {
    "tinylens-license-plate-detector-small": "https://huggingface.co/tinylens/license-plate-detector-small/resolve/1b6f82f3be16c1fa1214576807721202275357e7/onnx/model.onnx",
    "tinylens-license-plate-detector-base": "https://huggingface.co/tinylens/license-plate-detector-base/resolve/ed709402b28728add4d6a39d64850ad4ba4b4865/onnx/model.onnx",
}


# SHA-256 of the exact files that were evaluated (docs/evaluation). A mismatch means the upstream
# file changed (or was tampered with): setup stops so an unreviewed model never runs silently.
PINNED_SHA256 = {
    "(rapidocr wheel)/PP-OCRv6_det_small.onnx": "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "(rapidocr wheel)/PP-OCRv6_rec_small.onnx": "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    "(rapidocr wheel)/ch_ppocr_mobile_v2.0_cls_mobile.onnx": "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
    "ocr/fast_plate_ocr/cct-s-v2-global-model/cct_s_v2_global.onnx": "384bbbd2cea3ef54761d3df70822ef3a349ee1a112aeafddbe0e3ba06bc6e47b",
    "ocr/fast_plate_ocr/cct-s-v2-global-model/cct_s_v2_global_plate_config.yaml": "0335c74a305173bb6f393efed0fde03cadeaa0b649ed8e19f431016d8232d0a6",
    "plate_detector/yolo-v9-t-384-license-plate-end2end/yolo-v9-t-384-license-plates-end2end.onnx": "888397b96d761c89db40bc9c305838e8652660f5e282c2cadebbe8d2951a77a8",
    "plate_detector/yolo-v9-t-640-license-plate-end2end/yolo-v9-t-640-license-plates-end2end.onnx": "c3c1026ca7d0585dd88084d68182dd897113712fa734ae1557ca70174440c076",
    "plate_detector/tinylens-license-plate-detector-small/model.onnx": "c30c931be34b0ac05ef02595030b6a5a2877a8adecb7c062a703457e2145a2f0",
    "plate_detector/tinylens-license-plate-detector-base/model.onnx": "7d39a2fb552c5c36f61af8c8618a74a77ea058dca48b38612d784389e1fd50e0",
    "vehicle/yolox_s.onnx": "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063",
    "vehicle/yolox_tiny.onnx": "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  exists: {dest.relative_to(ROOT)}")
        return
    print(f"  downloading {url}")
    tmp = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "QueenWashModelSetup/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r, tmp.open("wb") as fh:
        while chunk := r.read(1 << 20):
            fh.write(chunk)
    tmp.replace(dest)


def main() -> int:
    from app.vision.runtime import onnxruntime

    onnxruntime()  # loads the runtime (applies the Windows VC++ fix) before model libraries import it
    manifest: dict[str, dict] = {}
    errors: list[str] = []

    print("[1/4] YOLOX vehicle detectors")
    for name, url in YOLOX.items():
        try:
            fetch(url, MODELS / "vehicle" / name)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")

    if "--include-unlicensed" in sys.argv:
        print("[2/4] EVALUATION ONLY: open-image-models YOLOv9 plate detectors (weights licence UNCLEAR)")
        from open_image_models.detection.core.hub import download_model as download_detector

        for name in UNLICENSED_PLATE_DETECTORS:
            try:
                download_detector(name, save_directory=MODELS / "plate_detector" / name)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{name}: {e}")
    else:
        print("[2/4] Skipping open-image-models YOLOv9 plate detectors (licence unclear; --include-unlicensed to fetch for evaluation)")

    print("[2b/4] Plate detectors (tinylens D-FINE, Apache-2.0) - default")
    for name, url in TINYLENS.items():
        try:
            fetch(url, MODELS / "plate_detector" / name / "model.onnx")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")

    print("[3/4] Plate OCR (fast-plate-ocr)")
    from fast_plate_ocr.inference.hub import download_model as download_ocr

    for name in OCR_MODELS:
        try:
            download_ocr(name, save_directory=MODELS / "ocr" / "fast_plate_ocr" / name)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")

    print("[4/4] RapidOCR (PP-OCR) text detector + recogniser (bundled in the rapidocr wheel)")
    try:
        import rapidocr

        bundled = Path(rapidocr.__file__).parent / "models"
        for f in sorted(bundled.glob("*.onnx")):
            manifest[f"(rapidocr wheel)/{f.name}"] = {"bytes": f.stat().st_size, "sha256": sha256(f)}
        if not any(bundled.glob("PP-OCRv6_rec*.onnx")):
            errors.append("rapidocr: bundled PP-OCRv6 models not found")
    except Exception as e:  # noqa: BLE001
        errors.append(f"rapidocr: {e}")

    for f in sorted(MODELS.rglob("*")):
        if f.is_file() and f.suffix in (".onnx", ".yaml", ".txt") and f.name != "MANIFEST.json":
            manifest[str(f.relative_to(MODELS).as_posix())] = {"bytes": f.stat().st_size, "sha256": sha256(f)}
    for key, expected in PINNED_SHA256.items():
        got = manifest.get(key, {}).get("sha256")
        if got is None:
            if any(n in key for n in UNLICENSED_PLATE_DETECTORS) and "--include-unlicensed" not in sys.argv:
                continue  # not requested
            errors.append(f"{key}: missing")
        elif got != expected:
            errors.append(f"{key}: SHA-256 mismatch (expected {expected[:12]}..., got {got[:12]}...). "
                          "Delete the file and re-run; if it persists, review the new upstream file before updating PINNED_SHA256.")
    (MODELS / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\n{len(manifest)} model files recorded in models/MANIFEST.json")
    if errors:
        print("ERRORS:\n  " + "\n  ".join(errors))
        return 1
    print("All models ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
