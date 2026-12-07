"""UT-13 · Confirmation expiry (bank-backend/bank_main.py: CONFIRMATION_TTL_SECONDS).

Report: a pending transfer whose expiry time has passed is no longer found.
"""
import time

import pytest

A = "1111111111111"


@pytest.fixture(autouse=True)
def clean_pending(bank):
    bank._pending.clear()
    yield
    bank._pending.clear()


def test_ut13_ttl_is_120_seconds(bank):
    assert bank.CONFIRMATION_TTL_SECONDS == 120


def test_ut13_new_pending_transfer_expires_in_ttl(bank):
    before = time.time()
    pt = bank.create_pending(A, 20000.0, "علی", True, "t")
    assert before + 119 <= pt.expires_at <= time.time() + 121


def test_ut13_expired_transfer_is_not_found(bank):
    pt = bank.create_pending(A, 20000.0, "علی", True, "t")
    pt.expires_at = time.time() - 1
    assert bank.get_pending(pt.token, A) is None
    assert pt.token not in bank._pending          # purged, not just hidden


def test_ut13_after_ttl_has_passed(bank, monkeypatch):
    pt = bank.create_pending(A, 20000.0, "علی", True, "t")
    real = time.time
    monkeypatch.setattr(bank.time, "time", lambda: real() + bank.CONFIRMATION_TTL_SECONDS + 1)
    assert bank.get_pending(pt.token, A) is None
