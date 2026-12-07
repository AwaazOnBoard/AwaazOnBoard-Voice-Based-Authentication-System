"""DF-02 · Detector configuration and fail-safe behaviour (spoof_detector.SpoofDetector).

AWAAZ_SPOOF_MODE = off | monitor (default) | enforce. If the checkpoint is missing the detector
switches itself off and the API keeps working: score_file() never raises and never blocks.
"""
import pytest

from src.verification.spoof_detector import DEFAULT_THRESHOLD, SpoofDetector

MISSING = "models/__does_not_exist__.pt"


@pytest.fixture(autouse=True)
def no_env(monkeypatch):
    for k in ("AWAAZ_SPOOF_MODE", "AWAAZ_SPOOF_THRESHOLD", "AWAAZ_SPOOF_CKPT"):
        monkeypatch.delenv(k, raising=False)


def test_df02_default_mode_is_monitor():
    assert SpoofDetector(ckpt_path=MISSING).mode == "monitor"


def test_df02_default_threshold_is_dev_eer_tau():
    assert SpoofDetector(ckpt_path=MISSING).threshold == DEFAULT_THRESHOLD == -0.8783


def test_df02_missing_checkpoint_disables_detector_without_error(tmp_path):
    det = SpoofDetector(ckpt_path=MISSING)
    assert det.available is False
    r = det.score_file(str(tmp_path / "any.wav"))
    assert r["verdict"] == "not_run" and r["blocks"] is False and r["score"] is None


def test_df02_off_mode_never_loads(monkeypatch):
    monkeypatch.setenv("AWAAZ_SPOOF_MODE", "off")
    det = SpoofDetector()
    assert det.mode == "off" and det.available is False and det.model is None


def test_df02_unknown_mode_falls_back_to_monitor(monkeypatch):
    monkeypatch.setenv("AWAAZ_SPOOF_MODE", "panic")
    assert SpoofDetector(ckpt_path=MISSING).mode == "monitor"


def test_df02_threshold_and_mode_from_environment(monkeypatch):
    monkeypatch.setenv("AWAAZ_SPOOF_MODE", "ENFORCE")
    monkeypatch.setenv("AWAAZ_SPOOF_THRESHOLD", "0.5")
    det = SpoofDetector(ckpt_path=MISSING)
    assert det.mode == "enforce" and det.threshold == 0.5
