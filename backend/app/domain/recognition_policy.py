"""When may a plate reading be accepted automatically (without staff confirmation)?

Pure function shared by the business flow (RecognitionService) and the diagnostics view
(AI Recognition & Testing page) so they never disagree.

Rule (all must hold, manual entries excepted):
1. the text is a confident Indian plate format (valid and not ambiguous);
2. OCR confidence >= ``threshold`` (default 0.85, PRD 4.4);
3. frame/engine agreement >= ``min_agreement`` when several readings exist;
4. corroboration: a reading supported by fewer than ``min_support`` independent readings
   (another OCR engine or another video frame producing exactly the same plate) must reach
   the stricter ``uncorroborated_threshold`` (default 0.97);
5. the plate text has no ``auto_issue`` (PlateAnalysis.auto_accept_issue): valid-looking but
   probably truncated readings (serial shorter than 4 digits, missing series letters) go to review.

Rule 4 was added after measuring a real failure on the sample set: the primary OCR model
dropped the last digit of a worn plate (DL2SN625 for DL2SN6252) with 0.92 confidence and the
truncated text is still a valid plate format. See docs/evaluation/ANPR_EVALUATION.md.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AcceptancePolicy:
    threshold: float = 0.85
    min_agreement: float = 0.6
    min_support: int = 2
    uncorroborated_threshold: float = 0.97


@dataclass(frozen=True)
class AcceptanceDecision:
    accepted: bool
    reason: str | None  # why NOT accepted (None when accepted)


def decide(
    *,
    confident_format: bool,
    confidence: float | None,
    agreement: float | None,
    support: int | None,
    manual: bool,
    policy: AcceptancePolicy,
    auto_issue: str | None = None,
) -> AcceptanceDecision:
    if not confident_format:
        return AcceptanceDecision(False, "not a confirmed Indian plate format")
    if manual:
        return AcceptanceDecision(True, None)
    if auto_issue:
        return AcceptanceDecision(False, auto_issue)
    if confidence is None:
        return AcceptanceDecision(False, "no confidence reported")
    if confidence < policy.threshold:
        return AcceptanceDecision(False, f"confidence {confidence:.2f} below {policy.threshold:.2f}")
    if agreement is not None and agreement < policy.min_agreement:
        return AcceptanceDecision(False, f"readings disagree (agreement {agreement:.0%})")
    # support=None means the producer does not report it (e.g. an external ANPR camera).
    # uncorroborated_threshold >= 1.0 is "strict mode": a single engine/frame never auto-accepts,
    # whatever its score (some engines report exactly 1.0).
    if support is not None and support < policy.min_support and (policy.uncorroborated_threshold >= 1.0 or confidence < policy.uncorroborated_threshold):
        return AcceptanceDecision(
            False,
            f"only {support} independent reading(s) of this plate and confidence {confidence:.2f} is below {policy.uncorroborated_threshold:.2f}",
        )
    return AcceptanceDecision(True, None)
