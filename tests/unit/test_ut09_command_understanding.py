"""UT-09 · Command understanding (bank-backend/bank_main.py: parse_command).

Report (Urdu shown in Roman script there; the tests use Urdu script):
  "mera balance batao"                    -> balance
  "paanch sau rupay Ali ko bhejo"          -> transfer 500
  "bees hazaar rupay Usman ko transfer karo" -> transfer 20,000
  "aik lakh rupay bhejo"                   -> transfer 100,000
  "paise mat bhejo"                        -> negated (no money moves)
  "Ali ko paise bhejo"                     -> amount needed
"""
import pytest


@pytest.mark.parametrize(
    "utterance, intent, amount",
    [
        ("میرا بیلنس بتاؤ", "CHECK_BALANCE", None),
        ("پانچ سو روپے علی کو بھیجو", "TRANSFER", 500.0),
        ("بیس ہزار روپے عثمان کو ٹرانسفر کرو", "TRANSFER", 20000.0),
        ("ایک لاکھ روپے بھیجو", "TRANSFER", 100000.0),
        ("پیسے مت بھیجو", "NEGATED", None),
        ("علی کو پیسے بھیجو", "NEEDS_AMOUNT", None),
    ],
    ids=["balance", "transfer_500", "transfer_20000", "transfer_100000", "negated", "needs_amount"],
)
def test_ut09_intent_and_amount(bank, utterance, intent, amount):
    parsed = bank.parse_command(utterance)
    assert parsed.intent == intent
    assert parsed.amount == amount


def test_ut09_roman_urdu_balance_request(bank):
    assert bank.parse_command("mera balance batao").intent == "CHECK_BALANCE"


def test_ut09_negation_never_produces_a_transfer(bank):
    assert bank.parse_command("پانچ سو روپے علی کو مت بھیجو").intent != "TRANSFER"


def test_ut09_unrelated_speech_is_unknown(bank):
    assert bank.parse_command("آج موسم بہت اچھا ہے").intent == "UNKNOWN"
