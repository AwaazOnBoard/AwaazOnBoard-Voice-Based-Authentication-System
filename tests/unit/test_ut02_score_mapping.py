"""UT-02 · Score mapping (backend/main.py).

The verify routes turn the raw ECAPA cosine into the "UX score" shown to agents
(match 0.80-1.00, non-match 0.00-0.79); _raw_cosine_from_confidence inverts it for the
logs page. Report: the threshold 0.2393 maps to 0.80, values below it map below 0.80,
and the inverse returns the original cosine.

The forward mapping is written inline in /authenticate/verify and /authenticate/continuous,
so it is reproduced here; test_ut02_forward_formula_matches_main_py guards that copy.
"""
import inspect

import pytest

T = 0.2393


def ux_from_cosine(cos: float) -> float:
    """Same formula as main.py verify_voice / continuous_verify."""
    if cos >= T:
        ux = 0.80 + ((cos - T) / (1.0 - T)) * 0.20
    else:
        ux = ((cos - (-1.0)) / (T - (-1.0))) * 0.79
    return max(0.0, min(1.0, ux))


def test_ut02_threshold_constant(awaaz):
    assert awaaz.ECAPA_EER_THRESHOLD == T


def test_ut02_forward_formula_matches_main_py(awaaz):
    src = inspect.getsource(awaaz)
    assert "ux_score = 0.80 + ((ai_similarity_score - OPTIMAL_THRESHOLD) / (1.0 - OPTIMAL_THRESHOLD)) * 0.20" in src
    assert "ux_score = ((ai_similarity_score - (-1.0)) / (OPTIMAL_THRESHOLD - (-1.0))) * 0.79" in src


def test_ut02_threshold_maps_to_0_80():
    assert ux_from_cosine(T) == pytest.approx(0.80)


def test_ut02_end_points():
    assert ux_from_cosine(1.0) == pytest.approx(1.0)
    assert ux_from_cosine(-1.0) == pytest.approx(0.0)


@pytest.mark.parametrize("cos", [-1.0, -0.5, 0.0, 0.1, 0.2392])
def test_ut02_below_threshold_maps_below_0_80(cos):
    assert ux_from_cosine(cos) < 0.80


@pytest.mark.parametrize("cos", [-0.9, -0.5, 0.0, 0.1, 0.2393, 0.3, 0.55, 0.9, 1.0])
def test_ut02_inverse_returns_original_cosine(awaaz, cos):
    assert awaaz._raw_cosine_from_confidence(ux_from_cosine(cos)) == pytest.approx(cos, abs=1e-4)


def test_ut02_inverse_of_missing_score_is_none(awaaz):
    assert awaaz._raw_cosine_from_confidence(None) is None
