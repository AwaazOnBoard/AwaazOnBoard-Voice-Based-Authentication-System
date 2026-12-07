"""UT-07 · Spoken prompt (backend/src/verification/challenge_generator.py: stitch_audio_prompt).

Report: stitching the prompt for 1-2-3 from the Urdu digit clips gives a mono WAV at 8,000 Hz.

The real clips (backend/data/audio_digits/0-9.wav) are git-ignored, so the first test builds
stand-in clips (16 kHz stereo, to prove the conversion); the second uses the real clips when present.
"""
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from src.verification.challenge_generator import ChallengeGenerator

REAL_DIGITS = Path("data/audio_digits")   # conftest runs the suite from backend/


def _stitch(prompt_dir, tmp_path, monkeypatch, seq=(1, 2, 3)):
    monkeypatch.chdir(tmp_path)           # stitch_audio_prompt writes tmp_challenge_*.wav to the cwd
    result = ChallengeGenerator(prompt_audio_dir=str(prompt_dir)).stitch_audio_prompt(list(seq))
    out = tmp_path / result["audio_file_path"]
    data, sr = sf.read(out)
    return result, data, sr


def test_ut07_prompt_is_mono_8khz_wav(tmp_path, monkeypatch):
    clips = tmp_path / "clips"
    clips.mkdir()
    t = np.arange(int(0.4 * 16000)) / 16000
    for d in range(10):
        tone = 0.3 * np.sin(2 * np.pi * (300 + 50 * d) * t)
        sf.write(clips / f"{d}.wav", np.stack([tone, tone], axis=1), 16000)

    result, data, sr = _stitch(clips.resolve(), tmp_path, monkeypatch)
    assert result["sequence"] == [1, 2, 3]
    assert sr == 8000
    assert data.ndim == 1                                  # mono
    # three 0.4 s clips plus 250 ms of silence after each one
    assert len(data) / sr == pytest.approx(3 * (0.4 + 0.25), abs=0.02)


def test_ut07_missing_digit_clip_raises(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError):
        ChallengeGenerator(prompt_audio_dir=str(empty)).stitch_audio_prompt([1, 2, 3])


@pytest.mark.skipif(not all((REAL_DIGITS / f"{d}.wav").exists() for d in (1, 2, 3)),
                    reason="real Urdu digit clips (backend/data/audio_digits) not present")
def test_ut07_real_urdu_clips_give_mono_8khz_wav(tmp_path, monkeypatch):
    result, data, sr = _stitch(REAL_DIGITS.resolve(), tmp_path, monkeypatch)
    assert sr == 8000 and data.ndim == 1 and len(data) > 0
