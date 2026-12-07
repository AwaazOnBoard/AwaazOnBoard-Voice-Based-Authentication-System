"""CT-01 · Liveness stage with the real Whisper "small" model (report Table "Liveness Stage Results").

30 random challenges. Each spoken answer is stitched from the system's pre-recorded Urdu digit clips
at the telephone rate (8 kHz) and converted to 16 kHz mono exactly as /authenticate/verify converts
every upload (pydub). Each answer is then checked
  * against its own challenge      -> how often a correct answer is accepted (report: 29 / 30)
  * against a different challenge  -> a replayed recording answering a new prompt (report: 0 / 30)

Slow (loads Whisper "small", ~2 s per transcription on a 2-core CPU): run with  -m slow
Needs backend/data/audio_digits/0-9.wav (git-ignored) and the cached Whisper "small" weights.
A per-challenge table is written to tests/results/ct01_whisper_liveness_latest.txt.
"""
import random
import statistics
import time
from pathlib import Path

import pytest

DIGITS = Path("data/audio_digits")       # conftest runs the suite from backend/
RESULTS = Path(__file__).resolve().parents[1] / "results" / "ct01_whisper_liveness_latest.txt"
N = 30

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not all((DIGITS / f"{d}.wav").exists() for d in range(10)),
                       reason="Urdu digit clips (backend/data/audio_digits/0-9.wav) not present"),
]


def _answer_wav(seq, tmp_path, idx):
    """Telephone-rate answer (8 kHz) -> 16 kHz mono WAV, as the API does with each upload."""
    from pydub import AudioSegment
    audio = AudioSegment.empty()
    for d in seq:
        audio += AudioSegment.from_wav(str(DIGITS / f"{d}.wav")) + AudioSegment.silent(duration=250)
    tel = tmp_path / f"answer_{idx:02d}_8k.wav"
    audio.set_frame_rate(8000).set_channels(1).export(tel, format="wav")
    clean = tmp_path / f"answer_{idx:02d}_16k.wav"
    AudioSegment.from_file(tel).set_frame_rate(16000).set_channels(1).export(clean, format="wav")
    return str(clean)


def test_ct01_whisper_small_liveness(tmp_path):
    from src.verification.digit_asr import UrduASRInference
    from src.verification.liveness_validator import LivenessValidator

    t0 = time.perf_counter()
    asr = UrduASRInference(model_size="small")          # same size as main.py
    load_s = time.perf_counter() - t0
    validator = LivenessValidator(pass_threshold=0.80)

    rng = random.Random(2026)                          # reproducible draw of challenges
    rows, accepted, replay_accepted, times, replay_scores = [], 0, 0, [], []
    for i in range(N):
        challenge = [rng.randrange(10) for _ in range(3)]
        other = challenge
        while other == challenge:
            other = [rng.randrange(10) for _ in range(3)]

        path = _answer_wav(challenge, tmp_path, i)
        t = time.perf_counter()
        heard = asr.transcribe(path)
        times.append(time.perf_counter() - t)

        own = validator.evaluate_challenge(challenge, heard)
        replay = validator.evaluate_challenge(other, heard)
        accepted += own["liveness_passed"]
        replay_accepted += replay["liveness_passed"]
        replay_scores.append(replay["confidence_score"])
        rows.append(f"{i + 1:>2}  {'-'.join(map(str, challenge))}  heard={' '.join(heard):<28} "
                    f"own={own['confidence_score']:>6.2f} {'PASS' if own['liveness_passed'] else 'FAIL'}  "
                    f"replay {'-'.join(map(str, other))}={replay['confidence_score']:>6.2f} "
                    f"{'ACCEPTED' if replay['liveness_passed'] else 'rejected'}  {times[-1]:.1f}s")

    summary = (
        f"CT-01 Whisper 'small' liveness, {N} challenges, 8 kHz answers -> 16 kHz\n"
        f"Correct answers accepted : {accepted} / {N} ({100 * accepted / N:.1f} %)\n"
        f"Replayed answers accepted: {replay_accepted} / {N} (highest replay similarity {max(replay_scores):.1f} %)\n"
        f"Transcription time       : median {statistics.median(times):.1f} s, fastest {min(times):.1f} s, slowest {max(times):.1f} s\n"
        f"Model load               : {load_s:.0f} s\n"
    )
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(summary + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    print("\n" + summary)

    assert accepted >= 27, summary          # report: 29 / 30
    assert replay_accepted == 0, summary    # report: 0 / 30
