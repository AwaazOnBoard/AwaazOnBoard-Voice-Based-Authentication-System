"""UT-03 · Forensic log classification (backend/main.py: _classify_auth_log, _auth_channel).

Report: a PASS row and FAIL rows with gatekeeper, liveness and biometric reasons get the
correct verdict and blocked stage; the channel is detected as command or login.
"""
import pytest


@pytest.mark.parametrize(
    "status, reason, verdict, stage",
    [
        ("PASS", None, "PASS", None),
        ("FAIL", "Gatekeeper Rejected: REJECT: Multiple speakers (2) detected.", "BLOCKED_LIVENESS", "gatekeeper"),
        ("FAIL", "Gatekeeper Rejected: REJECT: No human speech detected.", "BLOCKED_LIVENESS", "gatekeeper"),
        ("FAIL", "Liveness Failed: Audio did not match the requested prompt.", "BLOCKED_LIVENESS", "liveness"),
        ("FAIL", "Biometric FAIL: voiceprint mismatch", "BLOCKED_BIOMETRIC", "biometric"),
        ("FAIL", "Deepfake Suspected: synthetic-speech score -3.10", "BLOCKED_LIVENESS", "deepfake"),
        ("FAIL", "something unexpected", "FAIL", None),
    ],
    ids=["pass", "gatekeeper_multi", "gatekeeper_silence", "liveness", "biometric", "deepfake", "unknown"],
)
def test_ut03_verdict_and_blocked_stage(awaaz, status, reason, verdict, stage):
    assert awaaz._classify_auth_log(status, reason) == (verdict, stage)


def test_ut03_pass_is_case_insensitive(awaaz):
    assert awaaz._classify_auth_log("pass", "ignored") == ("PASS", None)


@pytest.mark.parametrize(
    "session_id, reason, channel",
    [
        ("tx_command:ab12cd34", None, "command"),
        ("3f2b8c1e-1d2a-4c55-9e1b-0a9d1c2b3e4f", None, "login"),
        (None, "Continuous Auth: biometric mismatch", "command"),
        (None, None, "login"),
    ],
    ids=["command_request_id", "login_uuid", "continuous_reason", "empty"],
)
def test_ut03_channel_detection(awaaz, session_id, reason, channel):
    assert awaaz._auth_channel(session_id, reason) == channel
