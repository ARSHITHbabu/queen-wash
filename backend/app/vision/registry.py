"""Loads and holds the active AI models; exposes their status for diagnostics.

Model selection comes from branch settings (``models.*``) so a different detector or OCR
can be selected without code changes, provided its adapter exists.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import get_settings

log = logging.getLogger(__name__)

LICENCES = {
    "vehicle": {"licence": "Apache-2.0", "source": "https://github.com/Megvii-BaseDetection/YOLOX", "commercial": "cleared"},
    # The default plate detector since the 2026-12 audit (docs/COMMERCIAL_LICENSING_AUDIT.md).
    "plate_detector": {
        "licence": "Apache-2.0 weights (D-FINE, Apache-2.0); trained on Open Images V7 (boxes CC BY 4.0, images CC BY 2.0) - attribution in docs/LICENCES.md",
        "source": "https://huggingface.co/tinylens/license-plate-detector-small",
        "commercial": "cleared (Apache-2.0; new publisher - provenance documented, not independently corroborated)",
    },
    # Evaluation only: never the default, not downloaded unless explicitly requested.
    "plate_detector_unclear": {
        "licence": "Code MIT; weights licence UNCLEAR (trained with GPL-3.0 YOLOv9 on web-scraped data)",
        "source": "https://github.com/ankandrew/open-image-models",
        "commercial": "NOT CLEARED - evaluation only; do not use in commercial production",
    },
    "fast_plate_ocr": {"licence": "MIT (code and weights, per maintainer)", "source": "https://github.com/ankandrew/fast-plate-ocr", "commercial": "cleared (MIT)"},
    "rapidocr": {"licence": "Apache-2.0 (RapidOCR + PaddleOCR PP-OCR models)", "source": "https://github.com/RapidAI/RapidOCR", "commercial": "cleared"},
}

def plate_licence_key(name: str | None) -> str:
    """tinylens-* detectors are Apache-2.0; anything else (open-image-models YOLOv9) is not cleared."""
    return "plate_detector" if (name or "").startswith("tinylens-") else "plate_detector_unclear"


DEFAULT_MODELS = {
    "vehicle_detector": "yolox_s",
    "plate_detector": "tinylens-license-plate-detector-small",
    "ocr_model": "cct-s-v2-global-model",
}


@dataclass
class LoadedModels:
    vehicle: Any = None
    plate: Any = None
    ocr: Any = None  # EnsembleRecognizer
    errors: dict[str, str] = field(default_factory=dict)
    loaded_at: float | None = None
    load_seconds: float | None = None
    config: dict[str, Any] = field(default_factory=dict)


class ModelRegistry:
    def __init__(self, models_dir: Path | None = None, threads: int | None = None) -> None:
        s = get_settings()
        self.models_dir = models_dir or s.models_dir
        self.threads = threads or s.vision_threads
        self._lock = threading.Lock()
        self.inference_lock = threading.Lock()  # serialise CPU inference across jobs/streams
        self._models: LoadedModels | None = None

    # -------------------------------------------------------------- files
    @staticmethod
    def _safe(name: str) -> str:
        # Model names come from owner settings: refuse anything that could leave models/ (audit I3).
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", name or "") or ".." in name:
            raise ValueError(f"invalid model name {name!r}")
        return name

    def _vehicle_path(self, name: str) -> Path:
        name = self._safe(name)
        return self.models_dir / "vehicle" / f"{name}.onnx"

    def _plate_path(self, name: str) -> Path | None:
        d = self.models_dir / "plate_detector" / self._safe(name)
        return next(iter(sorted(d.glob("*.onnx"))), None) if d.exists() else None

    def _ocr_paths(self, name: str) -> tuple[Path | None, Path | None]:
        self._safe(name)
        d = self.models_dir / "ocr" / "fast_plate_ocr" / name
        if not d.exists():
            return None, None
        return next(iter(sorted(d.glob("*.onnx"))), None), next(iter(sorted(d.glob("*.yaml"))), None)

    def available(self) -> dict[str, list[str]]:
        md = self.models_dir
        return {
            "vehicle_detector": sorted(p.stem for p in (md / "vehicle").glob("*.onnx")) if (md / "vehicle").exists() else [],
            "plate_detector": sorted(p.name for p in (md / "plate_detector").iterdir() if p.is_dir()) if (md / "plate_detector").exists() else [],
            "ocr_model": sorted(p.name for p in (md / "ocr" / "fast_plate_ocr").iterdir() if p.is_dir()) if (md / "ocr" / "fast_plate_ocr").exists() else [],
        }

    # -------------------------------------------------------------- loading
    def load(self, config: dict[str, Any] | None = None) -> LoadedModels:
        from app.vision.ocr import EnsembleRecognizer, FastPlateOcr, RapidOcrPlate
        from app.vision.plate_detector import create_plate_detector
        from app.vision.yolox_detector import YoloxVehicleDetector

        cfg = {**DEFAULT_MODELS, **(config or {})}
        engines_wanted = cfg.get("ocr_engines") or ["fast_plate_ocr", "rapidocr"]
        m = LoadedModels(config=cfg)
        t0 = time.perf_counter()
        try:
            p = self._vehicle_path(cfg["vehicle_detector"])
            if not p.exists():
                raise FileNotFoundError(f"{p} missing - run scripts/download_models.py")
            m.vehicle = YoloxVehicleDetector(p, threads=self.threads)
        except Exception as e:  # noqa: BLE001
            m.errors["vehicle_detector"] = str(e)
        try:
            p = self._plate_path(cfg["plate_detector"])
            if p is None:
                raise FileNotFoundError(f"plate detector {cfg['plate_detector']} missing - run scripts/download_models.py")
            m.plate = create_plate_detector(p, threads=self.threads)
        except Exception as e:  # noqa: BLE001
            m.errors["plate_detector"] = str(e)
        engines = []
        if "fast_plate_ocr" in engines_wanted:
            try:
                onnx, yaml = self._ocr_paths(cfg["ocr_model"])
                if not onnx or not yaml:
                    raise FileNotFoundError(f"OCR model {cfg['ocr_model']} missing - run scripts/download_models.py")
                engines.append(FastPlateOcr(onnx, yaml, threads=self.threads))
            except Exception as e:  # noqa: BLE001
                m.errors["fast_plate_ocr"] = str(e)
        if "rapidocr" in engines_wanted:
            try:
                engines.append(RapidOcrPlate(threads=self.threads))
            except Exception as e:  # noqa: BLE001
                m.errors["rapidocr"] = str(e)
        if engines:
            m.ocr = EnsembleRecognizer(engines)
        else:
            m.errors.setdefault("ocr", "no OCR engine could be loaded")
        m.loaded_at = time.time()
        m.load_seconds = round(time.perf_counter() - t0, 2)
        for k, v in m.errors.items():
            log.error("model %s unavailable: %s", k, v)
        return m

    def get(self, config: dict[str, Any] | None = None) -> LoadedModels:
        with self._lock:
            wanted = {**DEFAULT_MODELS, **(config or {})}
            if self._models is None or (config is not None and self._models.config != wanted):
                self._models = self.load(wanted)
            return self._models

    def reload(self, config: dict[str, Any] | None = None) -> LoadedModels:
        with self._lock:
            self._models = self.load(config)
            return self._models

    @property
    def loaded(self) -> LoadedModels | None:
        return self._models

    def ready(self) -> bool:
        m = self._models
        return bool(m and m.vehicle and m.plate and m.ocr)

    # -------------------------------------------------------------- diagnostics
    def info(self) -> dict[str, Any]:
        from app.vision.runtime import runtime_info

        manifest_path = self.models_dir / "MANIFEST.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        m = self._models
        cfg = m.config if m else DEFAULT_MODELS
        ocr_names = [e.name for e in m.ocr.engines] if m and m.ocr else []
        components = [
            {
                "role": "vehicle_detector",
                "name": cfg.get("vehicle_detector"),
                "loaded": bool(m and m.vehicle),
                "version": getattr(m.vehicle, "version", None) if m else None,
                "error": (m.errors.get("vehicle_detector") if m else None),
                **LICENCES["vehicle"],
            },
            {
                "role": "plate_detector",
                "name": cfg.get("plate_detector"),
                "loaded": bool(m and m.plate),
                "version": getattr(m.plate, "version", None) if m else None,
                "error": (m.errors.get("plate_detector") if m else None),
                **LICENCES[plate_licence_key(cfg.get("plate_detector"))],
            },
            {
                "role": "ocr:fast_plate_ocr",
                "name": cfg.get("ocr_model"),
                "loaded": "fast_plate_ocr" in ocr_names,
                "version": cfg.get("ocr_model"),
                "error": (m.errors.get("fast_plate_ocr") if m else None),
                **LICENCES["fast_plate_ocr"],
            },
            {
                "role": "ocr:rapidocr",
                "name": "PP-OCRv6 small (det+rec)",
                "loaded": "rapidocr" in ocr_names,
                "version": "PP-OCRv6-small",
                "error": (m.errors.get("rapidocr") if m else None),
                **LICENCES["rapidocr"],
            },
        ]
        return {
            "runtime": runtime_info(),
            "models_dir": str(self.models_dir),
            "loaded": m is not None,
            "ready": self.ready(),
            "loaded_at": m.loaded_at if m else None,
            "load_seconds": m.load_seconds if m else None,
            "components": components,
            "available": self.available(),
            "files": manifest,
        }


registry = ModelRegistry()
