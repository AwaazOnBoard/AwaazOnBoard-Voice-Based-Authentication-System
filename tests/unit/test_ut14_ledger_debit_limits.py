"""UT-14 · Ledger debit and limits (bank-backend/bank_main.py: validate_transfer, execute_transfer).

Report: debit PKR 1,500 -> balance reduced by exactly 1,500 with an "FS" reference; amounts above
the balance, above PKR 500,000 and below PKR 1, and an overdraft attempt, are all refused and the
balance is unchanged. Runs on a throwaway SQLite ledger (see conftest.py).
"""
import pytest
from fastapi import HTTPException

CNIC = "1111111111111"


@pytest.fixture()
def account(bank, bank_db):
    acc = bank.Account(cnic=CNIC, full_name="Test Holder", balance=50000.0)
    bank_db.add(acc)
    bank_db.commit()
    return acc


def test_ut14_debit_reduces_balance_exactly(bank, bank_db, account):
    txn = bank.execute_transfer(bank_db, account, 1500.0, "علی", "پندرہ سو روپے علی کو بھیجو")
    assert account.balance == 48500.0
    assert txn.reference.startswith("FS")
    assert txn.amount == 1500.0 and txn.balance_after == 48500.0 and txn.direction == "DEBIT"


@pytest.mark.parametrize(
    "amount, status",
    [(60000.0, 400), (600000.0, 400), (0.5, 422)],
    ids=["above_balance", "above_500k_limit", "below_1_pkr"],
)
def test_ut14_invalid_amounts_are_refused(bank, account, amount, status):
    with pytest.raises(HTTPException) as exc:
        bank.validate_transfer(account, amount)
    assert exc.value.status_code == status
    assert account.balance == 50000.0


def test_ut14_overdraft_is_refused_and_balance_unchanged(bank, bank_db, account):
    bank.execute_transfer(bank_db, account, 1500.0, "علی", "t")
    with pytest.raises(HTTPException) as exc:
        bank.execute_transfer(bank_db, account, 60000.0, "علی", "t")
    assert exc.value.status_code == 400
    bank_db.refresh(account)
    assert account.balance == 48500.0
    assert bank_db.query(bank.Transaction).count() == 1      # no ledger row for the refused debit


def test_ut14_limits(bank):
    assert bank.VOICE_TRANSFER_LIMIT_PKR == 500_000.0
    assert bank.MIN_TRANSFER_PKR == 1.0
    assert bank.HIGH_VALUE_THRESHOLD_PKR == 10_000.0
