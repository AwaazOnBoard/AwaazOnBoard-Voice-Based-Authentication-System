"""UT-11 · Confirmation decision (bank-backend/bank_main.py: confirmation_decision).

Report: "haan confirm karo" -> confirm; "Confirm transaction" -> confirm;
"nahin, confirm mat karo" -> cancel (the negation wins); an unrelated sentence -> unclear.
"""
import pytest


@pytest.mark.parametrize(
    "utterance, decision",
    [
        ("ہاں کنفرم کرو", "confirm"),
        ("Confirm transaction", "confirm"),
        ("نہیں، کنفرم مت کرو", "cancel"),
        ("آج موسم بہت اچھا ہے", "unclear"),
        ("haan confirm karo", "confirm"),
        ("don't confirm", "cancel"),
    ],
    ids=["urdu_confirm", "english_confirm", "negation_wins", "unrelated", "roman_confirm", "english_negation"],
)
def test_ut11_confirmation_decision(bank, utterance, decision):
    assert bank.confirmation_decision(utterance) == decision
