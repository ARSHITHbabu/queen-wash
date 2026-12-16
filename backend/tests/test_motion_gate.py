"""Motion gating (app/vision/motion.py): skips only unchanging frames with no active vehicle."""

from __future__ import annotations

import numpy as np

from app.vision.motion import MotionGate


def _scene(x: int | None = None) -> np.ndarray:
    img = np.full((360, 640, 3), 90, np.uint8)
    img[300:, :] = 60  # floor
    if x is not None:
        img[150:260, x : x + 160] = (200, 200, 220)  # a "vehicle"
    return img


def test_static_empty_scene_is_skipped_but_keepalive_still_analyses():
    g = MotionGate(keepalive_seconds=2.0)
    t = 0.0
    decisions = []
    for _ in range(20):  # 4 s at 5 fps
        decisions.append(g.should_analyse(_scene(), t, active_tracks=False))
        t += 0.2
    assert decisions[0] is True  # first frame always analysed
    assert 2 <= sum(decisions) <= 3  # first frame + one keepalive per 2 s
    assert g.skipped >= 17


def test_moving_vehicle_and_active_tracks_are_always_analysed():
    g = MotionGate()
    g.should_analyse(_scene(), 0.0, active_tracks=False)
    for i, x in enumerate(range(0, 400, 40), start=1):
        assert g.should_analyse(_scene(x), i * 0.2, active_tracks=False), f"moving vehicle skipped at x={x}"
    # vehicle stopped in the bay: unchanging frames, but a track is active -> keep analysing
    for i in range(10):
        assert g.should_analyse(_scene(400), 3.0 + i * 0.2, active_tracks=True)


def test_sensor_noise_does_not_count_as_motion():
    rng = np.random.default_rng(0)
    g = MotionGate(keepalive_seconds=100)
    base = _scene()
    g.should_analyse(base, 0.0, active_tracks=False)
    for i in range(10):
        noisy = np.clip(base.astype(np.int16) + rng.integers(-6, 7, base.shape), 0, 255).astype(np.uint8)
        assert not g.should_analyse(noisy, 0.2 * (i + 1), active_tracks=False)
