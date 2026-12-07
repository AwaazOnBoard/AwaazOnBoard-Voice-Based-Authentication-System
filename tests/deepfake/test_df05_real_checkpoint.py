"""DF-05 · Real checkpoint smoke test (needs backend/models/deepfake_xlsr_sls_ft2.pt, ~0.7 GB).

Loads the deployed ft2 model exactly as the API does and scores a clip end to end.
Skipped automatically when the git-ignored checkpoint is absent. Takes ~10-20 s and ~2.4 GB RAM.
Excluded from the default run; run it alone:
    python -m pytest tests/deepfake/test_df05_real_checkpoint.py -m model -v
"""
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from src.verification.spoof_detector import DEFAULT_CKPT, SpoofDetector

pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(not Path(DEFAULT_CKPT).exists(), reason=f"{DEFAULT_CKPT} not present"),
]


@pytest.fixture(scope="module")
def detector():
    det = SpoofDetector(ckpt_path=DEFAULT_CKPT, mode="monitor")
    assert det.available, "checkpoint present but failed to load"
    return det


def test_df05_scores_a_clip_end_to_end(detector, tmp_path):
    rng = np.random.default_rng(0)
    t = np.arange(16000 * 4) / 16000
    clip = (0.3 * np.sin(2 * np.pi * 180 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t))
            + 0.01 * rng.standard_normal(len(t))).astype("float32")
    path = tmp_path / "clip.wav"
    sf.write(path, clip, 16000)
    r = detector.score_file(str(path))
    assert r["verdict"] in ("real", "suspected_fake")
    assert isinstance(r["score"], float) and np.isfinite(r["score"])
    assert r["blocks"] is False                         # monitor mode never blocks


def test_df05_scoring_is_deterministic(detector, tmp_path):
    path = tmp_path / "noise.wav"
    sf.write(path, (0.1 * np.random.default_rng(1).standard_normal(16000 * 3)).astype("float32"), 16000)
    assert detector.score_file(str(path))["score"] == detector.score_file(str(path))["score"]
