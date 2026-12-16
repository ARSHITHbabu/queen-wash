"""Input source adapters. Every adapter yields the same standardised ``Frame``.

* ImageFrameSource  – a single uploaded image
* VideoFrameSource  – an uploaded / recorded video file, sampled at ``sample_fps``
* StreamFrameSource – RTSP/HTTP IP camera, DVR/NVR channel, or local webcam (live)

The recognition pipeline consumes ``Frame`` objects only, so adding a new camera type or a
vendor SDK means writing one more adapter here.
"""

from __future__ import annotations

import os

import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)


@dataclass
class Frame:
    index: int  # index in the original stream/file
    t: float  # seconds since source start
    captured_at: datetime  # wall-clock capture time (UTC)
    image: np.ndarray  # BGR


@dataclass
class SourceInfo:
    width: int | None
    height: int | None
    fps: float | None
    frame_count: int | None
    duration_seconds: float | None


class ImageFrameSource:
    def __init__(self, path: Path, captured_at: datetime) -> None:
        self.path = path
        self.captured_at = captured_at
        data = np.fromfile(str(path), dtype=np.uint8)  # unicode-safe on Windows
        self.image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if self.image is None:
            raise ValueError("file is not a readable image")

    def info(self) -> SourceInfo:
        h, w = self.image.shape[:2]
        return SourceInfo(w, h, None, 1, None)

    def frames(self) -> Iterator[Frame]:
        yield Frame(0, 0.0, self.captured_at, self.image)

    def close(self) -> None:
        pass


class VideoFrameSource:
    def __init__(self, path: Path, started_at: datetime, sample_fps: float = 5.0, max_side: int = 1920) -> None:
        self.path = path
        self.started_at = started_at
        self.cap = cv2.VideoCapture(str(path))
        if not self.cap.isOpened():
            raise ValueError("file is not a readable video")
        self.fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 0) or 25.0
        n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.frame_count = n if n > 0 else None
        self.step = max(1, round(self.fps / max(0.1, sample_fps)))
        self.max_side = max_side

    def info(self) -> SourceInfo:
        w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0) or None
        h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0) or None
        dur = self.frame_count / self.fps if self.frame_count else None
        return SourceInfo(w, h, self.fps, self.frame_count, dur)

    @property
    def sampled_total(self) -> int | None:
        return (self.frame_count + self.step - 1) // self.step if self.frame_count else None

    def frames(self) -> Iterator[Frame]:
        idx = 0
        while True:
            ok = self.cap.grab()
            if not ok:
                break
            if idx % self.step == 0:
                ok, img = self.cap.retrieve()
                if not ok or img is None:
                    break
                img = _limit(img, self.max_side)
                t = idx / self.fps
                yield Frame(idx, t, self.started_at + timedelta(seconds=t), img)
            idx += 1

    def close(self) -> None:
        self.cap.release()


STREAM_OPEN_TIMEOUT_MS = 5000
STREAM_READ_TIMEOUT_MS = 5000
# RTSP over TCP: UDP (FFmpeg's default) drops packets on busy Wi-Fi/LANs and smears frames, which
# ruins plate crops. Must be set before the first capture opens; an operator-set value wins.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


class StreamFrameSource:
    """Live source. ``url`` is an RTSP/HTTP URL, or a webcam index given as an int."""

    def __init__(self, url: str | int, sample_fps: float = 3.0, max_side: int = 1920, reconnect_seconds: float = 5.0) -> None:
        self.url = url
        self.sample_fps = sample_fps
        self.max_side = max_side
        self.reconnect_seconds = reconnect_seconds
        self.cap: cv2.VideoCapture | None = None
        self.connected = False
        self.last_error: str | None = None
        self._stop = False

    def _open(self) -> bool:
        if self.cap is not None:
            self.cap.release()
        if isinstance(self.url, int):
            self.cap = cv2.VideoCapture(self.url)
        else:
            # Without explicit timeouts OpenCV's FFmpeg backend blocks for 30 s on open and on every
            # read of a dead/unplugged camera (measured: 30.0 s vs 3.1 s with a 3 s timeout).
            self.cap = cv2.VideoCapture(
                self.url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, STREAM_OPEN_TIMEOUT_MS, cv2.CAP_PROP_READ_TIMEOUT_MSEC, STREAM_READ_TIMEOUT_MS]
            )
        self.connected = bool(self.cap.isOpened())
        if not self.connected:
            self.last_error = "could not open stream"
        return self.connected

    def info(self) -> SourceInfo:
        if not self.cap:
            return SourceInfo(None, None, None, None, None)
        return SourceInfo(int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None, int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None, self.cap.get(cv2.CAP_PROP_FPS) or None, None, None)

    def stop(self) -> None:
        self._stop = True

    def frames(self) -> Iterator[Frame]:
        start = time.monotonic()
        idx = 0
        next_at = 0.0
        while not self._stop:
            if not self.connected and not self._open():
                time.sleep(self.reconnect_seconds)
                continue
            assert self.cap is not None
            ok = self.cap.grab()  # keep draining the buffer so we always analyse the latest frame
            if not ok:
                self.connected = False
                self.last_error = "stream read failed"
                continue
            now = time.monotonic() - start
            if now < next_at:
                continue
            ok, img = self.cap.retrieve()
            if not ok or img is None:
                continue
            next_at = now + 1.0 / max(0.1, self.sample_fps)
            yield Frame(idx, now, datetime.now(timezone.utc), _limit(img, self.max_side))
            idx += 1

    def close(self) -> None:
        self._stop = True
        if self.cap is not None:
            self.cap.release()


def _limit(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    s = max_side / max(h, w)
    return cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img


def probe_video(path: Path) -> SourceInfo:
    src = VideoFrameSource(path, datetime.now(timezone.utc))
    try:
        return src.info()
    finally:
        src.close()
