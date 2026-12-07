"""UT-12 · Confirmation token rules (bank-backend/bank_main.py: create_pending / get_pending / discard_pending).

Report: a token used with another account's CNIC is rejected; a second high-value transfer for the
same account replaces the first token; a token cannot be used twice.
"""
import pytest

A = "1111111111111"
B = "3333333333333"


@pytest.fixture(autouse=True)
def clean_pending(bank):
    bank._pending.clear()
    yield
    bank._pending.clear()


def test_ut12_token_is_bound_to_its_account(bank):
    pt = bank.create_pending(A, 20000.0, "علی", True, "بیس ہزار روپے علی کو بھیجو")
    assert bank.get_pending(pt.token, A) is pt
    assert bank.get_pending(pt.token, B) is None


def test_ut12_new_transfer_replaces_the_old_token(bank):
    first = bank.create_pending(A, 20000.0, "علی", True, "t1")
    second = bank.create_pending(A, 30000.0, "عثمان", True, "t2")
    assert bank.get_pending(first.token, A) is None
    assert bank.get_pending(second.token, A) is second


def test_ut12_other_accounts_tokens_are_untouched(bank):
    a = bank.create_pending(A, 20000.0, "علی", True, "t1")
    b = bank.create_pending(B, 15000.0, "علی", True, "t2")
    assert bank.get_pending(a.token, A) is a and bank.get_pending(b.token, B) is b


def test_ut12_token_cannot_be_used_twice(bank):
    pt = bank.create_pending(A, 20000.0, "علی", True, "t1")
    assert bank.discard_pending(pt.token) is pt
    assert bank.discard_pending(pt.token) is None
    assert bank.get_pending(pt.token, A) is None


def test_ut12_tokens_are_unguessable(bank):
    tokens = {bank.create_pending(f"{i:013d}", 20000.0, "x", False, "t").token for i in range(50)}
    assert len(tokens) == 50 and all(len(t) >= 32 for t in tokens)
