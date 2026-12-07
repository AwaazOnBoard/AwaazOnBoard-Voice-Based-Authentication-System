"""UT-15 · Bank CNIC normalisation (bank-backend/bank_main.py: normalize_cnic).

Report: "11111-1111111-1" -> "1111111111111".
"""
import pytest


@pytest.mark.parametrize(
    "raw, clean",
    [("11111-1111111-1", "1111111111111"), ("33333 3333333 3", "3333333333333"), ("", ""), (None, "")],
    ids=["dashes", "spaces", "empty", "none"],
)
def test_ut15_normalize_cnic(bank, raw, clean):
    assert bank.normalize_cnic(raw) == clean
