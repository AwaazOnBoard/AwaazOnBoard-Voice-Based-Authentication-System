"""DF-01 · Deepfake detector preprocessing (backend/src/verification/spoof_detector.py: preprocess).

The service must feed the model exactly what the frozen evaluation fed it (report Section 4.4):
16 kHz mono -> 7 kHz low-pass -> trim leading/trailing silence -> peak-normalise to 0.95 ->
one window of the first 64,600 samples (tiled if the clip is shorter).
"""
import numpy as np
import pytest

from src.verification import spoof_detector as sd
from src.verification.xlsr_sls import WINDOW

SR = 16000


def _tone(seconds, sr=SR, hz=440.0, amp=0.5):
    t = np.arange(int(seconds * sr)) / sr
    return (amp * np.sin(2 * np.pi * hz * t)).astype("float32")


def test_df01_window_is_64600_samples():
    assert WINDOW == 64600


@pytest.mark.parametrize("seconds", [1.0, 4.04, 8.0], ids=["short_tiled", "exact", "long_cut"])
def test_df01_output_is_one_fixed_float32_window(seconds):
    x = sd.preprocess(_tone(seconds), SR)
    assert x.shape == (WINDOW,) and x.dtype == np.float32


def test_df01_peak_is_normalised_to_0_95():
    x = sd.preprocess(_tone(5.0, amp=0.1), SR)
    assert float(np.max(np.abs(x))) == pytest.approx(0.95, abs=0.02)


def test_df01_stereo_is_mixed_to_mono():
    mono = _tone(5.0)
    x = sd.preprocess(np.stack([mono, mono], axis=1), SR)
    assert x.shape == (WINDOW,)


def test_df01_telephone_8khz_audio_is_resampled_to_16khz():
    # 2 s at 8 kHz = 32,000 samples at 16 kHz -> tiled to the full window
    x = sd.preprocess(_tone(2.0, sr=8000), 8000)
    assert x.shape == (WINDOW,)


def test_df01_leading_silence_is_trimmed():
    clip = np.concatenate([np.zeros(SR, dtype="float32"), _tone(5.0)])
    x = sd.preprocess(clip, SR)
    # with 1 s of silence kept, the first 0.5 s would be ~0; trimming keeps at most ~0.1 s of it
    assert float(np.max(np.abs(x[: int(0.5 * SR)]))) > 0.5


def test_df01_content_above_7khz_is_removed():
    x = sd.preprocess(_tone(5.0, hz=7800.0) + _tone(5.0, hz=1000.0), SR)
    spec = np.abs(np.fft.rfft(x))
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    level = lambda hz: spec[np.argmin(np.abs(freqs - hz))]
    assert 20 * np.log10(level(1000) / level(7800)) > 20.0
