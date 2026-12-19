"""Indian registration plate normalisation, validation and near-match logic (PRD 4.5).

Rules:
* Canonical form: uppercase, no separators, RTO padded to two digits (``KL07AB1234``).
* The raw OCR text is always preserved by callers; this module never mutates it.
* Uncertain characters are NEVER silently replaced. Positional OCR fixes
  (0/O, 1/I, 8/B, 5/S, 2/Z, 6/G) are only offered as ranked *candidates* that
  staff confirm in the review queue.
* Reads whose RTO/number split cannot be determined (e.g. ``KL71234``) are
  flagged ambiguous rather than guessed.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from enum import StrEnum

# Ministry of Road Transport state/UT codes, including legacy codes still on the road.
STATE_CODES = frozenset(
    "AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY "
    "RJ SK TN TR TS TG UK UA UP WB".split()
)

# Positional confusions (blueprint normaliser spec).
LETTER_TO_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "B": "8", "S": "5", "Z": "2", "G": "6"}
DIGIT_TO_LETTER = {"0": "O", "1": "I", "8": "B", "5": "S", "2": "Z", "6": "G"}
# Symmetric pairs considered "the same glyph" for near matching.
CONFUSABLE_PAIRS = frozenset(
    frozenset(p) for p in [("0", "O"), ("0", "D"), ("0", "Q"), ("1", "I"), ("1", "L"), ("8", "B"), ("5", "S"), ("2", "Z"), ("6", "G")]
)

_STANDARD = re.compile(r"^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{1,4})$")
_BH = re.compile(r"^(\d{2})BH(\d{4})([A-Z]{1,2})$")
_TEMPORARY = re.compile(r"^T(\d{2})(\d{2})([A-Z]{2})(\d{4})([A-Z]{1,2})$")
_OTHER = re.compile(r"^[A-Z0-9]{4,12}$")

# A series-less plate (KL159051) is a real, valid format - older registrations and many state transport
# buses carry one - but it is ALSO exactly what an OCR read looks like when the series letters are dropped
# (AP135409 for AP13K5409, the commonest wrong acceptance on the calibration split). So it is valid, shown
# as such, and routed to review with this reason unless separate evidence exists (see recognition_service).
SERIES_LESS_ISSUE = "series-less registration (valid older/government format, but OCR may have dropped the series letters) - confirm"


class PlateFormat(StrEnum):
    STANDARD = "STANDARD"
    BH = "BH"
    TEMPORARY = "TEMPORARY"
    OTHER = "OTHER"  # manual entry only (dealer, defence, foreign...)
    INVALID = "INVALID"


@dataclass(frozen=True)
class PlateCandidate:
    canonical: str
    display: str
    format: PlateFormat
    fixes: int
    note: str


@dataclass
class PlateAnalysis:
    raw: str
    cleaned: str
    canonical: str | None = None
    display: str | None = None
    format: PlateFormat = PlateFormat.INVALID
    is_valid: bool = False
    is_ambiguous: bool = False
    issues: list[str] = field(default_factory=list)
    candidates: list[PlateCandidate] = field(default_factory=list)

    @property
    def is_confident_format(self) -> bool:
        """Valid and unambiguous: eligible for automatic linking."""
        return self.is_valid and not self.is_ambiguous

    @property
    def auto_accept_issue(self) -> str | None:
        """Why an OCR reading of this plate must not be accepted WITHOUT a human, even though the
        text is a valid format (None = no objection). Never alters the text; only routes it to review.

        Measured on the calibration split of the Bapatla dataset (docs/DATASET_EVALUATION.md): almost
        every wrong automatic acceptance was a valid-looking truncation - the last digit dropped
        (AP27BY129 for AP27BY1292) or the series letters dropped (AP135409 for AP13K5409). Standard
        plates print a 4-digit serial (leading zeros, e.g. 0063) and modern series always carry letters,
        so shorter readings are far more likely to be misreads than real plates.
        """
        if not self.is_confident_format:
            return "not a confirmed Indian plate format"
        if self.format == PlateFormat.STANDARD and self.canonical:
            m = _STANDARD.match(self.canonical)
            if m:
                _state, _rto, series, number = m.groups()
                if len(number) < 4:
                    return "registration number has fewer than 4 digits (plates print 4, e.g. 0063) - possibly truncated"
                if not series:
                    return SERIES_LESS_ISSUE
        return None

    @property
    def registration_form(self) -> str:
        """Which registration layout the text has (independent of OCR confidence):
        STANDARD (state, RTO, series letters, number), SERIES_LESS (state, RTO, number - older and
        many government/transport-undertaking registrations, e.g. KL 15 9051), BH, TEMPORARY, OTHER,
        AMBIGUOUS (RTO/number split unknown) or INVALID."""
        if not self.is_valid:
            return "INVALID"
        if self.is_ambiguous and not self.canonical:
            return "AMBIGUOUS"
        if self.format == PlateFormat.STANDARD and self.canonical:
            m = _STANDARD.match(self.canonical)
            if m and not m.group(3):
                return "SERIES_LESS"
        return self.format.value

    @property
    def is_series_less(self) -> bool:
        return self.registration_form == "SERIES_LESS"

    @property
    def is_auto_acceptable(self) -> bool:
        return self.auto_accept_issue is None

    def to_dict(self) -> dict:
        return {
            "raw": self.raw,
            "cleaned": self.cleaned,
            "canonical": self.canonical,
            "display": self.display,
            "format": self.format.value,
            "is_valid": self.is_valid,
            "is_ambiguous": self.is_ambiguous,
            "issues": self.issues,
            "candidates": [c.__dict__ | {"format": c.format.value} for c in self.candidates],
        }


def clean(raw: str | None) -> str:
    """Uppercase and strip everything except A-Z/0-9 (spaces, dots, dashes, OCR padding)."""
    if not raw:
        return ""
    return re.sub(r"[^A-Z0-9]", "", raw.upper())


def _strip_ind(s: str) -> str:
    # The "IND" hologram text often gets read as part of the plate.
    for variant in ("IND", "1ND", "INO"):
        if s.startswith(variant) and len(s) > 7:
            return s[len(variant) :]
        if s.endswith(variant) and len(s) > 7:
            return s[: -len(variant)]
    return s


def format_display(canonical: str, fmt: PlateFormat) -> str:
    if fmt == PlateFormat.STANDARD:
        m = _STANDARD.match(canonical)
        if m:
            return " ".join(p for p in m.groups() if p)
    if fmt == PlateFormat.BH:
        m = _BH.match(canonical)
        if m:
            return f"{m.group(1)} BH {m.group(2)} {m.group(3)}"
    if fmt == PlateFormat.TEMPORARY:
        m = _TEMPORARY.match(canonical)
        if m:
            return f"T{m.group(1)}{m.group(2)} {m.group(3)} {m.group(4)} {m.group(5)}"
    return canonical


def _standard(state: str, rto: str, series: str, number: str) -> str:
    return f"{state}{rto.zfill(2)}{series}{number}"


def analyse(raw: str | None, *, allow_other: bool = False, _suggest: bool = True) -> PlateAnalysis:
    """Validate and normalise one plate string.

    ``allow_other`` permits free-form manual entries (temporary/dealer/defence),
    which are accepted but marked ``OTHER``; OCR output is never accepted as OTHER.
    """
    cleaned = clean(raw)
    a = PlateAnalysis(raw=raw or "", cleaned=cleaned)
    if not cleaned:
        a.issues.append("empty")
        return a
    s = _strip_ind(cleaned)

    m = _BH.match(s)
    if m:
        year = int(m.group(1))
        a.canonical, a.format, a.is_valid = s, PlateFormat.BH, True
        if year < 21:
            a.is_ambiguous = True
            a.issues.append("BH series started in 2021; year looks wrong")
        a.display = format_display(s, PlateFormat.BH)
        return a

    m = _TEMPORARY.match(s)
    if m and m.group(3) in STATE_CODES:
        a.canonical, a.format, a.is_valid = s, PlateFormat.TEMPORARY, True
        a.display = format_display(s, PlateFormat.TEMPORARY)
        return a

    m = _STANDARD.match(s)
    if m:
        state, rto, series, number = m.groups()
        if state not in STATE_CODES:
            a.issues.append(f"unknown state code '{state}'")
        elif int(number) == 0:
            a.issues.append("registration number cannot be zero")
        elif int(rto) == 0:
            a.issues.append("RTO code cannot be 00")
        else:
            if not series:
                digits = rto + number
                if len(digits) != 6:
                    # e.g. KL71234: KL07 1234 or KL71 234? do not guess.
                    a.is_ambiguous = True
                    a.issues.append("RTO/number split is ambiguous without series letters")
                    for r_len in (1, 2):
                        r, n = digits[:r_len], digits[r_len:]
                        if 1 <= len(n) <= 4 and int(r) > 0 and int(n) > 0:
                            canon = _standard(state, r, "", n)
                            a.candidates.append(
                                PlateCandidate(canon, format_display(canon, PlateFormat.STANDARD), PlateFormat.STANDARD, 0, f"RTO {r.zfill(2)}")
                            )
                    a.format = PlateFormat.STANDARD
                    a.is_valid = True
                    a.canonical = None
                    return a
            if any(ch in "IO" for ch in series):
                a.is_ambiguous = True
                a.issues.append("series contains I or O (not issued in India; likely 1/0 misread)")
            a.canonical = _standard(state, rto, series, number)
            a.format, a.is_valid = PlateFormat.STANDARD, True
            a.display = format_display(a.canonical, PlateFormat.STANDARD)
            if a.is_ambiguous and _suggest:
                a.candidates = suggest_corrections(cleaned)
            return a

    if allow_other and _OTHER.match(s):
        a.canonical, a.format, a.is_valid, a.display = s, PlateFormat.OTHER, True, s
        a.issues.append("non-standard format accepted from manual entry")
        return a

    a.issues.append("does not match any supported Indian plate format")
    if _suggest:
        a.candidates = suggest_corrections(cleaned)
    return a


def _templates(length: int):
    """Yield (pattern, builder) for every standard/BH layout of this length. L=letter, D=digit."""
    for r_len, s_len, n_len in itertools.product((1, 2), (0, 1, 2, 3), (1, 2, 3, 4)):
        if 2 + r_len + s_len + n_len == length:
            yield "LL" + "D" * r_len + "L" * s_len + "D" * n_len, ("STD", r_len, s_len)
    for l_len in (1, 2):
        if 2 + 2 + 4 + l_len == length:
            yield "DD" + "LL" + "DDDD" + "L" * l_len, ("BH", l_len)


def suggest_corrections(cleaned: str, limit: int = 5) -> list[PlateCandidate]:
    """Rank possible readings by applying positional OCR fixes. Never auto-applied."""
    s = _strip_ind(cleaned)
    out: dict[str, tuple[bool, PlateCandidate]] = {}
    for pattern, spec in _templates(len(s)):
        fixed, fixes, ok = [], [], True
        for i, (ch, kind) in enumerate(zip(s, pattern)):
            if kind == "L" and ch.isdigit():
                if ch not in DIGIT_TO_LETTER:
                    ok = False
                    break
                fixed.append(DIGIT_TO_LETTER[ch])
                fixes.append(f"{ch}->{DIGIT_TO_LETTER[ch]}@{i + 1}")
            elif kind == "D" and ch.isalpha():
                if ch not in LETTER_TO_DIGIT:
                    ok = False
                    break
                fixed.append(LETTER_TO_DIGIT[ch])
                fixes.append(f"{ch}->{LETTER_TO_DIGIT[ch]}@{i + 1}")
            else:
                fixed.append(ch)
        if not ok:
            continue
        cand = "".join(fixed)
        if spec[0] == "BH" and cand[2:4] != "BH":
            continue
        if spec[0] == "STD" and cand[:2] not in STATE_CODES:
            continue
        res = analyse(cand, _suggest=False)
        if not res.is_valid or not res.canonical or (res.canonical == s and not fixes):
            continue
        if res.canonical in out and out[res.canonical][1].fixes <= len(fixes):
            continue
        note = ", ".join(fixes) or "reformatted"
        if res.is_ambiguous:
            note += " (still unusual)"
        out[res.canonical] = (
            res.is_ambiguous,
            PlateCandidate(res.canonical, res.display or res.canonical, res.format, len(fixes), note),
        )
    ranked = sorted(out.values(), key=lambda t: (t[0], t[1].fixes, t[1].canonical))
    clean_ones = [c for amb, c in ranked if not amb]
    return (clean_ones or [c for _, c in ranked])[:limit]


def _confusable(a: str, b: str) -> bool:
    return frozenset((a, b)) in CONFUSABLE_PAIRS


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


@dataclass(frozen=True)
class NearMatch:
    plate: str
    distance: int
    confusable_only: bool
    reason: str


def near_match(read: str, known: str) -> NearMatch | None:
    """PRD 4.4: 1 character different, or a common OCR swap, counts as a close match."""
    if not read or not known or read == known:
        return None
    if len(read) == len(known):
        diffs = [(x, y) for x, y in zip(read, known) if x != y]
        if diffs and all(_confusable(x, y) for x, y in diffs) and len(diffs) <= 2:
            return NearMatch(known, len(diffs), True, "OCR swap " + ", ".join(f"{x}/{y}" for x, y in diffs))
        if len(diffs) == 1:
            return NearMatch(known, 1, False, f"1 character different ({diffs[0][0]}/{diffs[0][1]})")
        return None
    if abs(len(read) - len(known)) == 1 and levenshtein(read, known) == 1:
        return NearMatch(known, 1, False, "1 character missing or extra")
    return None


def find_near_matches(read: str, known_plates: list[str], limit: int = 5) -> list[NearMatch]:
    matches = [m for p in known_plates if (m := near_match(read, p))]
    return sorted(matches, key=lambda m: (not m.confusable_only, m.distance, m.plate))[:limit]
