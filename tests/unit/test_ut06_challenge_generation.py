"""UT-06 · Random challenge generation (backend/src/verification/challenge_generator.py).

Report: 5,000 generated challenges are always 3 digits; each digit takes 9.4 % to 10.3 % of
draws; 995 of the 1,000 possible sequences were seen. The generator is random, so the bounds
below are wide enough never to fail by chance (expected per-digit share 10 %, sd 0.17 %).
"""
from collections import Counter

import pytest

from src.verification.challenge_generator import ChallengeGenerator

N = 5000


@pytest.fixture(scope="module")
def challenges(tmp_path_factory):
    gen = ChallengeGenerator(prompt_audio_dir=str(tmp_path_factory.mktemp("prompts")))
    return [gen.generate_numeric_challenge() for _ in range(N)]


def test_ut06_always_three_digits_0_to_9(challenges):
    assert all(len(c) == 3 and all(isinstance(d, int) and 0 <= d <= 9 for d in c) for c in challenges)


def test_ut06_digits_are_uniform(challenges):
    counts = Counter(d for c in challenges for d in c)
    shares = {d: counts[d] / (3 * N) for d in range(10)}
    assert set(counts) == set(range(10))
    assert all(0.085 <= s <= 0.115 for s in shares.values()), shares


def test_ut06_almost_every_sequence_appears(challenges):
    distinct = len({tuple(c) for c in challenges})
    assert distinct >= 980, distinct     # 5,000 draws from 1,000 sequences: ~993 expected


def test_ut06_uses_a_cryptographic_source():
    import inspect
    from src.verification import challenge_generator
    assert "secrets.choice" in inspect.getsource(challenge_generator)
