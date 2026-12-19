"""Vehicle-to-plate association (critical issue 5): a plate is tied to a vehicle only when exactly one
vehicle is plausible; otherwise the ambiguity is preserved instead of guessing. Pure geometry - no models."""

from __future__ import annotations

from types import SimpleNamespace

from app.vision.analyzer import FrameAnalyzer
from app.vision.processor import TrackingProcessor
from app.vision.types import Box, PlateDetection, VehicleDetection

W, H = 1920, 1080


def veh(x1, y1, x2, y2, t="BUS"):
    return VehicleDetection(Box(x1, y1, x2, y2), 0.9, t.lower(), t)


def plate(x1, y1, x2, y2):
    return PlateDetection(Box(x1, y1, x2, y2), 0.8)


def test_plate_just_below_a_cut_box_attaches_to_the_only_candidate():
    vehicles = [veh(100, 100, 600, 500)]
    p = [plate(300, 495, 380, 530)]  # centre (340, 512) below the box edge, inside the 8 % margin
    near, amb = FrameAnalyzer._associate_near(vehicles, p, {}, 0.08, W, H)
    assert near == {0: 0} and amb == set()


def test_plate_between_two_vehicles_is_left_ambiguous_not_guessed():
    vehicles = [veh(100, 100, 600, 500), veh(590, 100, 1100, 500)]
    p = [plate(570, 480, 620, 520)]  # centre on the shared edge -> both expanded boxes contain it
    near, amb = FrameAnalyzer._associate_near(vehicles, p, {}, 0.08, W, H)
    assert near == {} and amb == {0}


def test_vehicle_that_already_has_a_plate_does_not_take_a_second_one():
    vehicles = [veh(100, 100, 600, 500)]
    p = [plate(300, 400, 380, 440), plate(300, 495, 380, 530)]
    near, amb = FrameAnalyzer._associate_near(vehicles, p, {0: 0}, 0.08, W, H)
    assert near == {} and amb == set()


def test_far_away_plate_is_not_attached():
    near, amb = FrameAnalyzer._associate_near([veh(100, 100, 600, 500)], [plate(1500, 900, 1580, 940)], {}, 0.08, W, H)
    assert near == {} and amb == set()


class _Track:
    def __init__(self, tid, box):
        self.id, self._box = tid, box

    def predicted(self):
        return self._box


def _processor(tracks):
    p = TrackingProcessor.__new__(TrackingProcessor)
    p.tracker = SimpleNamespace(tracks=[_Track(i, b) for i, b in tracks], high=0.5)
    p.tracks = {i: SimpleNamespace(types={"BUS": 3}) for i, _ in tracks}
    return p


def _plate_only(x1, y1, x2, y2):
    return SimpleNamespace(vehicle=None, plate=plate(x1, y1, x2, y2), anchor_box=Box(x1, y1, x2, y2), confidence=0.8, association=None)


def test_plate_only_observation_joins_the_single_live_vehicle_track():
    p = _processor([(1, Box(100, 100, 600, 500))])
    ob = _plate_only(300, 420, 380, 460)
    box, conf = p._anchor(ob, vboxes=[])  # vehicle detector missed the bus this frame
    assert ob.association == "track" and box == Box(100, 100, 600, 500) and conf >= 0.5


def test_plate_only_observation_with_two_host_tracks_stays_plate_only():
    p = _processor([(1, Box(100, 100, 600, 500)), (2, Box(300, 100, 900, 500))])
    ob = _plate_only(400, 420, 480, 460)
    box, _ = p._anchor(ob, vboxes=[])
    assert ob.association == "ambiguous" and box == ob.anchor_box


def test_track_whose_vehicle_is_detected_this_frame_is_not_a_host():
    p = _processor([(1, Box(100, 100, 600, 500))])
    ob = _plate_only(300, 420, 380, 460)
    box, _ = p._anchor(ob, vboxes=[Box(105, 102, 598, 505)])  # bus detected: plate must associate in-frame instead
    assert ob.association is None and box == ob.anchor_box
