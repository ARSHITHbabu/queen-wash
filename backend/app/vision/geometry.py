"""Detection regions (ROI polygons) and virtual trigger lines in normalised [0..1] coordinates."""

from __future__ import annotations

from typing import Any


def point_in_polygon(x: float, y: float, polygon: list[list[float]]) -> bool:
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def in_roi(point_px: tuple[float, float], frame_w: int, frame_h: int, roi: list[list[float]] | None) -> bool:
    if not roi or len(roi) < 3:
        return True
    return point_in_polygon(point_px[0] / frame_w, point_px[1] / frame_h, roi)


def _side(p, a, b) -> float:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _segments_intersect(p1, p2, a, b) -> bool:
    d1, d2 = _side(p1, a, b), _side(p2, a, b)
    d3, d4 = _side(a, p1, p2), _side(b, p1, p2)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def line_crossing(prev_px, cur_px, frame_w: int, frame_h: int, line: dict[str, Any] | None) -> str | None:
    """Return 'in' / 'out' when the movement prev->cur crosses the trigger line, else None.

    'in' means moving to the left-hand side of the directed line start->end (cross product > 0).
    """
    if not line or "start" not in line or "end" not in line:
        return None
    a = (line["start"][0] * frame_w, line["start"][1] * frame_h)
    b = (line["end"][0] * frame_w, line["end"][1] * frame_h)
    if not _segments_intersect(prev_px, cur_px, a, b):
        return None
    return "in" if _side(cur_px, a, b) > 0 else "out"


def direction_allowed(direction: str | None, line: dict[str, Any] | None) -> bool:
    wanted = (line or {}).get("direction", "any")
    return wanted in (None, "any") or wanted == direction
