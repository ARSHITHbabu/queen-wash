"""ONNX Runtime loading.

On Windows, onnxruntime >= 1.2x needs a recent Microsoft Visual C++ runtime. Machines
with an old system ``msvcp140.dll`` crash on import. The ``msvc-runtime`` wheel
(installed into the virtualenv) ships current DLLs; we preload them so the fix
stays local to this project. Production machines should install the current VC++
Redistributable instead.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
_lock = threading.Lock()
_ort: Any = None
_error: str | None = None


def _preload_vc_runtime() -> None:
    if os.name != "nt":
        return
    for base in {Path(sys.prefix), Path(sys.base_prefix)}:
        for dll in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
            p = base / dll
            if p.exists() and base == Path(sys.prefix):
                try:
                    ctypes.WinDLL(str(p))
                except OSError as e:  # pragma: no cover
                    log.warning("could not preload %s: %s", p, e)


def onnxruntime():
    """Import onnxruntime once (thread-safe). Raises RuntimeError with a helpful message on failure."""
    global _ort, _error
    if _ort is not None:
        return _ort
    with _lock:
        if _ort is None:
            if _error:
                raise RuntimeError(_error)
            try:
                _preload_vc_runtime()
                import onnxruntime as ort  # noqa: PLC0415

                ort.set_default_logger_severity(3)
                _ort = ort
            except Exception as e:  # pragma: no cover - environment specific
                _error = (
                    f"onnxruntime failed to load ({e}). On Windows install the latest Visual C++ "
                    "Redistributable or `pip install msvc-runtime` in the virtualenv."
                )
                raise RuntimeError(_error) from e
    return _ort


def create_session(model_path: Path, threads: int = 4):
    ort = onnxruntime()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, threads)
    opts.inter_op_num_threads = 1
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])


def runtime_info() -> dict[str, Any]:
    try:
        ort = onnxruntime()
        return {"onnxruntime": ort.__version__, "providers": ort.get_available_providers(), "error": None}
    except RuntimeError as e:
        return {"onnxruntime": None, "providers": [], "error": str(e)}
