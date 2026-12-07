"""UT-04 · Super administrator detection (backend/main.py: _is_super_admin).

Report: "00000-0000000-0" is recognised as the super administrator, "1111111111111" is not.
"""


def test_ut04_dashed_super_admin_cnic_is_recognised(awaaz):
    assert awaaz._is_super_admin("00000-0000000-0") is True


def test_ut04_plain_super_admin_cnic_is_recognised(awaaz):
    assert awaaz._is_super_admin("0000000000000") is True


def test_ut04_ordinary_agent_is_not_super_admin(awaaz):
    assert awaaz._is_super_admin("1111111111111") is False


def test_ut04_constant(awaaz):
    assert awaaz.SUPER_ADMIN_CNIC == "0000000000000"
