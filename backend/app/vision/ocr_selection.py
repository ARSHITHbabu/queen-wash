"""Transparent selection of one plate reading from several OCR readings of the SAME plate crop.

Inputs are the readings of every engine on every image variant of one crop (original, low-light
enhanced, row-by-row for two-line plates). The previous rule picked the most confident reading,
which let a single truncated reading beat three agreeing ones (capability audit, commons:4:
KL38E5180 read by 3 of 4 readings; output KL38E510). Raw confidences from different models are
not comparable, so confidence is only the last tie-breaker here.

Ranking of candidate plates (all readings with the same canonical text form one candidate):

1. a confident Indian plate format (valid, unambiguous);
2. completeness: no sign of truncation (``serial < 4 digits`` is the strongest truncation sign,
   a series-less plate is a weaker one - legitimate for older/government registrations);
3. independent agreement: the number of DISTINCT engines that produced it (variants of the same
   crop read by the same engine are correlated and count once);
4. total readings that produced it (variants included; a weak signal of stability);
5. mean confidence.

Nothing is edited: the chosen reading is one of the engine outputs verbatim. Every candidate and
the reason for the choice are returned so the review queue and diagnostics can show them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain import plates
from app.vision.types import OcrResult


_DISTRACTORS = frozenset({"IND", "1ND", "INO", "INDIA"})


@dataclass
class Candidate:
    text: str  # cleaned text for invalid readings, canonical plate for valid ones
    canonical: str | None
    confident_format: bool
    completeness: int  # 2 complete, 1 series-less (possible dropped letters), 0 probably truncated
    engines: set[str] = field(default_factory=set)
    variants: set[str] = field(default_factory=set)
    readings: list[OcrResult] = field(default_factory=list)

    @property
    def mean_confidence(self) -> float:
        return sum(r.confidence for r in self.readings) / max(1, len(self.readings))

    def rank(self) -> tuple:
        if self.confident_format:
            return (1, self.completeness, len(self.engines), len(self.readings), self.mean_confidence)
        # No valid plate: show staff the most plate-like text (length closest to a full plate),
        # not the most repeated one - engines agree readily on distractors such as "IND".
        plausible = -abs(min(len(self.text), 11) - 10) if self.text not in _DISTRACTORS else -99
        return (0, plausible, self.mean_confidence, len(self.engines), len(self.readings))

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "canonical": self.canonical,
            "confident_format": self.confident_format,
            "completeness": ("complete", "series-less", "possibly truncated")[2 - self.completeness],
            "engines": sorted(self.engines),
            "variants": sorted(self.variants),
            "readings": len(self.readings),
            "mean_confidence": round(self.mean_confidence, 4),
        }


@dataclass
class Selection:
    best: OcrResult | None
    reason: str
    candidates: list[Candidate]

    def to_dict(self) -> dict:
        return {"reason": self.reason, "candidates": [c.to_dict() for c in self.candidates[:6]]}


def completeness(a: plates.PlateAnalysis) -> int:
    issue = a.auto_accept_issue if a.is_confident_format else None
    if issue is None:
        return 2
    if "fewer than 4 digits" in issue:
        return 0
    return 1


def group_readings(readings: list[OcrResult]) -> list[Candidate]:
    groups: dict[str, Candidate] = {}
    for r in readings:
        a = plates.analyse(r.text)
        key = a.canonical if (a.canonical and a.is_confident_format) else f"~{a.cleaned}"
        c = groups.get(key)
        if c is None:
            c = groups[key] = Candidate(
                text=a.canonical or a.cleaned,
                canonical=a.canonical if a.is_confident_format else None,
                confident_format=a.is_confident_format,
                completeness=completeness(a) if a.is_confident_format else 0,
            )
        c.engines.add(r.engine)
        c.variants.add(r.variant)
        c.readings.append(r)
    return sorted(groups.values(), key=lambda c: c.rank(), reverse=True)


def _representative(c: Candidate) -> OcrResult:
    # Prefer a reading of the original crop (what staff see), then the most confident.
    return max(c.readings, key=lambda r: (r.variant == "original", r.confidence))


def select(readings: list[OcrResult]) -> Selection:
    readings = [r for r in readings if r is not None and r.text]
    if not readings:
        return Selection(None, "no text read", [])
    cands = group_readings(readings)
    top = cands[0]
    best = _representative(top)
    if len(cands) == 1:
        reason = f"{len(top.engines)} engine(s), {len(top.readings)} reading(s), no disagreement"
    else:
        second = cands[1]
        if top.confident_format and not second.confident_format:
            reason = "only candidate in a valid Indian plate format"
        elif top.completeness > second.completeness:
            reason = f"complete reading preferred over '{second.text}' ({second.to_dict()['completeness']})"
        elif len(top.engines) > len(second.engines):
            reason = f"agreed by {len(top.engines)} engines vs {len(second.engines)} for '{second.text}'"
        elif len(top.readings) > len(second.readings):
            reason = f"{len(top.readings)} agreeing readings vs {len(second.readings)} for '{second.text}'"
        else:
            reason = f"higher mean confidence than '{second.text}' (tie on agreement)"
    return Selection(best, reason, cands)
