"""Indian mobile number validation (CUS-01): +91 followed by 10 digits starting 6-9."""

from __future__ import annotations

import re

_MOBILE = re.compile(r"^[6-9]\d{9}$")


def normalise_indian_mobile(raw: str | None) -> str | None:
    """Return E.164 (+91XXXXXXXXXX) or None if invalid."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0091"):
        digits = digits[4:]
    elif digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return f"+91{digits}" if _MOBILE.match(digits) else None


def mask_phone(phone: str | None) -> str | None:
    if not phone or len(phone) < 6:
        return phone
    return phone[:3] + "*" * (len(phone) - 7) + phone[-4:]
