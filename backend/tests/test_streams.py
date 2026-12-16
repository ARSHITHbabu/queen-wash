"""Live stream ingestion robustness."""

from __future__ import annotations

import time

import pytest

from app.ingest.sources import STREAM_OPEN_TIMEOUT_MS, StreamFrameSource


@pytest.mark.slow
def test_dead_camera_fails_fast_instead_of_blocking_30s():
    # 10.255.255.1 is a blackhole address on typical LANs: the TCP connect never completes.
    src = StreamFrameSource("rtsp://10.255.255.1:554/stream")
    t = time.monotonic()
    assert src._open() is False
    elapsed = time.monotonic() - t
    assert elapsed < STREAM_OPEN_TIMEOUT_MS / 1000 + 5, f"open blocked {elapsed:.1f} s"
    src.close()
