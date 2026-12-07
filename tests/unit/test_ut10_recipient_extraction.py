"""UT-10 · Recipient extraction (bank-backend/bank_main.py: parse_command -> extract_recipient).

Report: "paanch sau rupay Ali ko bhejo" -> the recipient is Ali.
"""


def test_ut10_recipient_is_ali(bank):
    assert bank.parse_command("پانچ سو روپے علی کو بھیجو").recipient == "علی"


def test_ut10_recipient_is_usman(bank):
    assert bank.parse_command("بیس ہزار روپے عثمان کو ٹرانسفر کرو").recipient == "عثمان"


def test_ut10_no_named_recipient(bank):
    assert bank.parse_command("ایک لاکھ روپے بھیجو").recipient is None
