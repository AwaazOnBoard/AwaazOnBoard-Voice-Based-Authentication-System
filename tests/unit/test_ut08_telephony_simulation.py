"""UT-08 · Telephone simulation (backend/src/audio/simulator.py: TelephonySimulator).

Report: a mix of a 100 Hz and a 1 kHz tone passed through the simulator comes out at 8 kHz,
the 100 Hz tone 19.2 dB below the 1 kHz tone (300-3400 Hz band-pass), with no clipping.
"""
import numpy as np
import pytest
import torch

from src.audio.simulator import TelephonySimulator

SR_IN = 16000


def _two_tone(seconds=2.0):
    t = torch.arange(int(SR_IN * seconds)) / SR_IN
    return (0.4 * torch.sin(2 * np.pi * 100 * t) + 0.4 * torch.sin(2 * np.pi * 1000 * t)).unsqueeze(0)


def _level(y, sr, hz):
    spec = np.abs(np.fft.rfft(y[0].numpy()))
    freqs = np.fft.rfftfreq(y.shape[1], 1 / sr)
    return spec[np.argmin(np.abs(freqs - hz))]


@pytest.fixture()
def output():
    torch.manual_seed(0)                               # the line noise is random
    return TelephonySimulator().process(_two_tone(), SR_IN)


def test_ut08_output_is_8khz(output):
    y, sr = output
    assert sr == 8000
    assert y.shape == (1, 16000)                       # 2 s at 8 kHz


def test_ut08_low_tone_is_attenuated_about_19_db(output):
    y, sr = output
    gap_db = 20 * np.log10(_level(y, sr, 1000) / _level(y, sr, 100))
    assert 17.0 <= gap_db <= 21.5, gap_db               # measured 19.1-19.2 dB


def test_ut08_no_clipping(output):
    y, _ = output
    assert float(y.abs().max()) <= 1.0


def test_ut08_loud_input_is_normalised_not_clipped():
    torch.manual_seed(0)
    y, _ = TelephonySimulator().process(_two_tone() * 5.0, SR_IN)
    assert float(y.abs().max()) <= 1.0 + 1e-6


def test_ut08_8khz_input_is_not_resampled():
    x = torch.randn(1, 8000)
    assert TelephonySimulator().resample(x, 8000) is x
