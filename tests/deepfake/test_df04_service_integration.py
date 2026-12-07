"""DF-04 · Deepfake result inside the services (backend/main.py and bank-backend/bank_main.py).

* Awaaz: an enforce-mode rejection is logged as BLOCKED_LIVENESS at stage "deepfake" with the
  "Deepfake Suspected" reason.
* FinSecure: build_forensics turns the Awaaz spoof_check into the deepfake row of the security
  audit (pass / flagged / fail / skipped / not_evaluated) and, in enforce mode, the blocking factor.
* The vendored model file in backend/ stays identical to deepfake/model/xlsr_sls.py.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _spoof(score, verdict, blocks, mode="monitor", available=True):
    return {"available": available, "mode": mode, "score": score, "threshold": -0.8783,
            "verdict": verdict, "blocks": blocks, "latency_ms": 700}


def test_df04_block_message_and_log_stage(awaaz):
    msg = awaaz._spoof_block_response(_spoof(-3.1, "suspected_fake", True, "enforce"))
    assert msg.startswith("Deepfake Suspected") and "-3.10" in msg and "-0.88" in msg
    assert awaaz._classify_auth_log("FAIL", msg) == ("BLOCKED_LIVENESS", "deepfake")


@pytest.mark.parametrize(
    "body, state",
    [
        ({"gatekeeper_score": 0.0, "message": "Gatekeeper FAIL: REJECT: No human speech detected."}, "skipped"),
        ({"gatekeeper_score": 1.0, "liveness_passed": True, "raw_similarity": 0.1,
          "spoof_check": _spoof(2.3, "real", False), "message": "Biometric FAIL"}, "pass"),
        ({"gatekeeper_score": 1.0, "liveness_passed": False, "raw_similarity": 0.5,
          "spoof_check": _spoof(-2.0, "suspected_fake", False), "message": "Liveness FAIL"}, "flagged"),
        ({"gatekeeper_score": 1.0, "liveness_passed": True, "raw_similarity": 0.1,
          "spoof_check": _spoof(None, "not_run", False, available=False), "message": "Biometric FAIL"}, "not_evaluated"),
    ],
    ids=["gatekeeper_stopped", "looks_real", "flagged_monitor", "detector_off"],
)
def test_df04_bank_audit_deepfake_row(bank, body, state):
    assert bank.build_forensics(body, "login")["checks"]["deepfake"] == state


def test_df04_bank_enforce_block_is_the_blocking_factor(bank):
    body = {"gatekeeper_score": 1.0, "liveness_score": 0, "liveness_passed": False,
            "spoof_check": _spoof(-3.1, "suspected_fake", True, "enforce"),
            "message": "Deepfake Suspected: synthetic-speech score -3.10 is not above the threshold -0.88. | Liveness/Biometric: Skipped."}
    f = bank.build_forensics(body, "login")
    assert f["primary_factor"] == "Deepfake suspected"
    assert f["checks"]["deepfake"] == "fail"
    assert f["checks"]["replay_defence"] == "skipped"       # challenge never evaluated
    assert f["flags"] == ["Deepfake suspected"]             # no false "Challenge mismatch"
    assert f["spoof"]["score"] == -3.1


def test_df04_vendored_model_file_is_identical():
    vendored = (ROOT / "backend/src/verification/xlsr_sls.py").read_text(encoding="utf-8").splitlines()
    original = (ROOT / "deepfake/model/xlsr_sls.py").read_text(encoding="utf-8").splitlines()
    if vendored and vendored[0].startswith("# Vendored copy"):
        vendored = vendored[1:]
    assert vendored == original
