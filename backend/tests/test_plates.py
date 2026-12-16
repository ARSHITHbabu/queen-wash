"""Indian plate parsing/validation. Uncertain characters must never be silently replaced."""

import pytest

from app.domain import plates
from app.domain.phone import mask_phone, normalise_indian_mobile


@pytest.mark.parametrize(
    "raw,canonical,fmt",
    [
        ("KL 07 AB 1234", "KL07AB1234", "STANDARD"),
        ("kl-07-ab-1234", "KL07AB1234", "STANDARD"),
        ("kl7a123", "KL07A123", "STANDARD"),
        ("INDKL07CD4567", "KL07CD4567", "STANDARD"),
        ("DL3CAB1234", "DL03CAB1234", "STANDARD"),
        ("22BH1234AB", "22BH1234AB", "BH"),
    ],
)
def test_valid_formats(raw, canonical, fmt):
    a = plates.analyse(raw)
    assert a.is_valid
    assert a.canonical == canonical
    assert a.format.value == fmt


def test_temporary_plate():
    a = plates.analyse("T0823KL1234A")
    assert a.format.value == "TEMPORARY"


def test_letter_o_in_district_is_not_silently_fixed():
    a = plates.analyse("KLO7AB1234")
    assert not a.is_valid
    assert a.canonical != "KL07AB1234"  # never auto-corrected
    assert "KL07AB1234" in [c.canonical for c in a.candidates]  # offered as a suggestion only


def test_ambiguous_series_less_plate():
    a = plates.analyse("KL71234")
    assert a.is_ambiguous
    assert not a.is_confident_format


def test_garbage_is_invalid_without_canonical():
    a = plates.analyse("HELLO")
    assert not a.is_valid
    assert a.canonical is None


def test_partial_read_is_not_completed():
    # A real failure case from the sample set: the model read only "KL11K".
    a = plates.analyse("KL11K")
    assert not a.is_valid
    assert a.canonical is None


def test_unknown_state_rejected_unless_manual_other():
    assert not plates.analyse("ZZ01AB1234").is_valid


def test_phone_normalisation_and_masking():
    assert normalise_indian_mobile("98470 12345") == "+919847012345"
    assert normalise_indian_mobile("+91 98470-12345") == "+919847012345"
    assert normalise_indian_mobile("12345") is None
    assert normalise_indian_mobile("5847012345") is None  # must start 6-9
    assert mask_phone("+919847012345").endswith("2345")
    assert "98470" not in mask_phone("+919847012345")


@pytest.mark.parametrize(
    "raw,ok",
    [
        ("KL07AB0063", True),  # 4-digit serial with leading zeros: fine
        ("KL07AB1234", True),
        ("22BH1234AB", True),  # BH series unaffected
        ("AP27BY129", False),  # last digit dropped (measured calibration failure)
        ("AP135409", False),  # series letters dropped (AP13K5409)
        ("KL07AB63", False),  # unpadded serial: valid format but not auto-accepted
    ],
)
def test_auto_accept_gate_routes_truncations_to_review(raw, ok):
    a = plates.analyse(raw)
    assert a.is_auto_acceptable is ok
    if not ok:
        # still a valid plate a human can confirm; the text itself is never altered
        assert a.canonical == plates.clean(raw) or a.canonical is None


def test_auto_accept_gate_in_policy_but_not_for_manual_entry():
    from app.domain.recognition_policy import AcceptancePolicy, decide

    a = plates.analyse("AP27BY129")
    d = decide(confident_format=a.is_confident_format, confidence=0.99, agreement=None, support=2, manual=False, policy=AcceptancePolicy(), auto_issue=a.auto_accept_issue)
    assert not d.accepted and "fewer than 4 digits" in d.reason
    m = decide(confident_format=a.is_confident_format, confidence=None, agreement=None, support=None, manual=True, policy=AcceptancePolicy(), auto_issue=a.auto_accept_issue)
    assert m.accepted
