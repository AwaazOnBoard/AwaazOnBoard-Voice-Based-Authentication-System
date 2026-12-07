"""DF-03 · Decision rule (spoof_detector.SpoofDetector.score_file) with a stand-in model.

The real 340 M-parameter model is replaced by a stub that returns chosen log-probabilities, so the
rule itself is tested: score = log p(real) - log p(fake); real iff score > threshold; a suspected
fake blocks ONLY in enforce mode (monitor reports and logs, never changes the decision).
"""
import math

import numpy as np
import pytest
import soundfile as sf
import torch

from src.verification.spoof_detector import SpoofDetector


class StubModel:
    """Returns log-softmax output [log p(fake), log p(real)] for a chosen p(real)."""

    def __init__(self, p_real):
        self.p_real = p_real

    def __call__(self, x):
        assert x.shape == (1, 64600)
        return torch.tensor([[math.log(1 - self.p_real), math.log(self.p_real)]])


@pytest.fixture()
def wav(tmp_path):
    path = tmp_path / "clip.wav"
    t = np.arange(16000 * 3) / 16000
    sf.write(path, (0.3 * np.sin(2 * np.pi * 220 * t)).astype("float32"), 16000)
    return str(path)


def _detector(mode, p_real, threshold=-0.8783):
    det = SpoofDetector(ckpt_path="models/__missing__.pt", mode=mode, threshold=threshold)
    det.model, det.available = StubModel(p_real), True
    return det


def test_df03_score_is_log_odds(wav):
    r = _detector("monitor", 0.9).score_file(wav)
    assert r["score"] == pytest.approx(math.log(0.9 / 0.1), abs=1e-3)


def test_df03_real_voice_passes_in_both_modes(wav):
    for mode in ("monitor", "enforce"):
        r = _detector(mode, 0.9).score_file(wav)
        assert r["verdict"] == "real" and r["blocks"] is False


def test_df03_fake_is_only_reported_in_monitor_mode(wav):
    r = _detector("monitor", 0.05).score_file(wav)
    assert r["verdict"] == "suspected_fake" and r["blocks"] is False


def test_df03_fake_is_blocked_in_enforce_mode(wav):
    r = _detector("enforce", 0.05).score_file(wav)
    assert r["verdict"] == "suspected_fake" and r["blocks"] is True


@pytest.mark.parametrize("offset, verdict", [(+0.01, "real"), (-0.01, "suspected_fake")], ids=["just_above", "just_below"])
def test_df03_threshold_boundary(wav, offset, verdict):
    thr = -0.8783
    p = 1 / (1 + math.exp(-(thr + offset)))          # p(real) whose log-odds is thr + offset
    assert _detector("enforce", p, threshold=thr).score_file(wav)["verdict"] == verdict


def test_df03_unreadable_audio_is_an_error_not_a_block(tmp_path):
    bad = tmp_path / "broken.wav"
    bad.write_bytes(b"not audio")
    r = _detector("enforce", 0.05).score_file(str(bad))
    assert r["verdict"] == "error" and r["blocks"] is False


def test_df03_result_reports_mode_threshold_and_latency(wav):
    r = _detector("monitor", 0.9).score_file(wav)
    assert r["mode"] == "monitor" and r["threshold"] == -0.8783 and isinstance(r["latency_ms"], int)
