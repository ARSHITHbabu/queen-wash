"""Plate OCR adapters and an ensemble.

* FastPlateOcr – fast-plate-ocr CCT models (MIT code + weights). Fixed 10-slot output, reads the
  whole crop; its global model was NOT trained on Indian plates (maintainer statement), so it
  is paired with a general text recogniser.
* RapidOcrPlate – RapidOCR (Apache-2.0) running PaddleOCR PP-OCR models on ONNX Runtime. Its text
  line detector separates the two rows of bike/lorry plates and distractor text ("IND",
  state names), which are then ordered top-to-bottom and joined.
* EnsembleRecognizer – runs the configured engines and picks the reading that passes Indian
  format validation with the highest confidence. It never edits characters; disagreements are
  reported as alternatives so the review queue can decide.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from app.domain import plates
from app.vision.runtime import onnxruntime
from app.vision.types import OcrResult

log = logging.getLogger(__name__)


class FastPlateOcr:
    def __init__(self, model_path: Path, config_path: Path, threads: int = 4) -> None:
        onnxruntime()  # ensure the runtime (and Windows DLL fix) is loaded first
        from fast_plate_ocr import LicensePlateRecognizer  # noqa: PLC0415

        ort = onnxruntime()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        self._rec = LicensePlateRecognizer(onnx_model_path=str(model_path), plate_config_path=str(config_path), device="cpu", sess_options=opts)
        self.name = "fast_plate_ocr"
        self.version = model_path.stem

    def recognize(self, crop_bgr: np.ndarray) -> OcrResult | None:
        rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB)
        pred = self._rec.run_one(rgb, return_confidence=True)
        text = (pred.plate or "").strip("_")
        if not text:
            return None
        probs = [float(p) for p in (pred.char_probs[: len(text)] if pred.char_probs is not None else [])]
        conf = float(np.mean(probs)) if probs else 0.0
        return OcrResult(text=text, confidence=conf, char_confidences=probs, engine=self.name, lines=1, min_char_confidence=min(probs) if probs else None)


class RapidOcrPlate:
    def __init__(self, threads: int = 4) -> None:
        onnxruntime()
        from rapidocr import RapidOCR  # noqa: PLC0415

        # PP-OCRv6 det/rec ONNX models ship inside the rapidocr wheel.
        self._engine = RapidOCR(
            params={
                "Global.log_level": "error",
                "Global.text_score": 0.3,
                "Global.use_cls": False,
                "EngineConfig.onnxruntime.intra_op_num_threads": threads,
            }
        )
        self.name = "rapidocr"
        self.version = "PP-OCRv6-small"

    def recognize(self, crop_bgr: np.ndarray) -> OcrResult | None:
        h, w = crop_bgr.shape[:2]
        # Upscale small crops; text detectors need ~30 px glyphs.
        scale = max(1.0, 96.0 / max(1, h))
        img = cv2.resize(crop_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC) if scale > 1 else crop_bgr
        img = cv2.copyMakeBorder(img, 12, 12, 12, 12, cv2.BORDER_REPLICATE)
        res = self._engine(img)
        txts = list(getattr(res, "txts", None) or [])
        if not txts:
            return None
        boxes = np.array(res.boxes) if res.boxes is not None else np.zeros((len(txts), 4, 2))
        scores = list(res.scores or [0.0] * len(txts))
        lines = []
        for t, b, s in zip(txts, boxes, scores):
            cleaned = plates.clean(t)
            if len(cleaned) < 1:
                continue
            ys, xs = b[:, 1], b[:, 0]
            lines.append({"text": cleaned, "score": float(s), "cy": float(ys.mean()), "x": float(xs.min()), "h": float(ys.max() - ys.min())})
        if not lines:
            return None
        lines.sort(key=lambda ln: (round(ln["cy"] / max(8.0, np.median([x["h"] for x in lines]) * 0.6)), ln["x"]))
        # Try contiguous runs of lines (drops header/footer distractor text) and prefer a valid plate.
        best: tuple | None = None
        for i in range(len(lines)):
            for j in range(i + 1, min(len(lines), i + 3) + 1):
                run = lines[i:j]
                text = "".join(ln["text"] for ln in run)
                n = sum(len(ln["text"]) for ln in run)
                conf = sum(ln["score"] * len(ln["text"]) for ln in run) / max(1, n)
                a = plates.analyse(text)
                rank = (a.is_valid and not a.is_ambiguous, a.is_valid, conf, len(text))
                if best is None or rank > best[0]:
                    best = (rank, text, conf, len(run))
        assert best is not None
        _, text, conf, nlines = best
        return OcrResult(text=text, confidence=float(conf), char_confidences=[], engine=self.name, lines=nlines)


@dataclass
class EnsembleOutput:
    best: OcrResult | None
    readings: list[OcrResult] = field(default_factory=list)


class EnsembleRecognizer:
    def __init__(self, engines: list) -> None:
        self.engines = engines
        self.name = "+".join(e.name for e in engines)
        self.version = "+".join(e.version for e in engines)

    def recognize_all(self, crop_bgr: np.ndarray) -> EnsembleOutput:
        readings: list[OcrResult] = []
        for e in self.engines:
            try:
                r = e.recognize(crop_bgr)
            except Exception:  # an engine failure must not stop the others
                log.exception("OCR engine %s failed", e.name)
                r = None
            if r is not None:
                readings.append(r)
        if not readings:
            return EnsembleOutput(None, [])

        def rank(r: OcrResult):
            a = plates.analyse(r.text)
            agree = sum(1 for o in readings if o is not r and plates.analyse(o.text).canonical == a.canonical and a.canonical)
            return (a.is_valid and not a.is_ambiguous, a.is_valid, agree, r.confidence)

        best = max(readings, key=rank)
        return EnsembleOutput(best, readings)

    def recognize(self, crop_bgr: np.ndarray) -> OcrResult | None:
        return self.recognize_all(crop_bgr).best


def classify_plate_colour(crop_bgr: np.ndarray) -> str | None:
    """Rough background colour of a plate crop (WHITE / YELLOW / GREEN / BLACK). Display hint only."""
    if crop_bgr is None or crop_bgr.size == 0:
        return None
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    h, s, v = (hsv[..., i].astype(np.float32) for i in range(3))
    # Background dominates the plate area; use pixels brighter than the median (glyphs are darker
    # on white/yellow/green plates).
    mask = v >= np.median(v)
    if mask.sum() < 10:
        return None
    hh, ss, vv = float(np.median(h[mask])), float(np.median(s[mask])), float(np.median(v[mask]))
    if vv < 70:
        return "BLACK"
    if ss < 60:
        return "WHITE"
    if 15 <= hh <= 38:
        return "YELLOW"
    if 40 <= hh <= 90:
        return "GREEN"
    return "WHITE" if ss < 90 else None


def sharpness(crop_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())
