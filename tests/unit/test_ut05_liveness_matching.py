"""UT-05 · Liveness fuzzy matching (backend/src/verification/liveness_validator.py).

Report: challenge 4-9-1 answered with 4-9-1 -> 100 % pass; with a replayed "2-4" -> 40 % fail;
with 4-9-2 -> 66.7 % fail (pass mark 80 %, as configured in main.py).
"""
import pytest

from src.verification.liveness_validator import LivenessValidator

CHALLENGE = [4, 9, 1]


@pytest.fixture()
def validator():
    return LivenessValidator(pass_threshold=0.80)


def test_ut05_exact_answer_passes_with_100(validator):
    r = validator.evaluate_challenge(CHALLENGE, ["char", "nau", "ek"])
    assert r["liveness_passed"] is True
    assert r["confidence_score"] == 100.0


def test_ut05_replayed_two_digit_clip_fails_with_40(validator):
    r = validator.evaluate_challenge(CHALLENGE, ["do", "char"])
    assert r["liveness_passed"] is False
    assert r["confidence_score"] == 40.0


def test_ut05_one_wrong_digit_fails_with_66_7(validator):
    r = validator.evaluate_challenge(CHALLENGE, ["char", "nau", "do"])
    assert r["liveness_passed"] is False
    assert r["confidence_score"] == 66.67


def test_ut05_silence_fails(validator):
    r = validator.evaluate_challenge(CHALLENGE, [])
    assert r["liveness_passed"] is False
    assert r["confidence_score"] == 0.0


def test_ut05_expected_sequence_is_reported_in_words(validator):
    r = validator.evaluate_challenge(CHALLENGE, ["char", "nau", "ek"])
    assert r["expected_sequence"] == ["char", "nau", "ek"]


def test_ut05_api_uses_80_percent_pass_mark(awaaz):
    import inspect
    assert "LivenessValidator(pass_threshold=0.80)" in inspect.getsource(awaaz)
