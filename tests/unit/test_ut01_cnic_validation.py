"""UT-01 · CNIC validation (backend/main.py: validate_cnic).

Report Table 4.x: "35202-1234567-1" is normalised to 13 digits; a 5-digit value, a value
containing a letter and a 14-digit value are rejected with HTTP 422.
"""
import pytest
from fastapi import HTTPException


def test_ut01_dashed_cnic_is_normalised_to_13_digits(awaaz):
    assert awaaz.validate_cnic("35202-1234567-1") == "3520212345671"


def test_ut01_spaces_are_also_stripped(awaaz):
    assert awaaz.validate_cnic("35202 1234567 1") == "3520212345671"


@pytest.mark.parametrize(
    "bad",
    ["12345", "35202-12345A7-1", "35202-1234567-12"],
    ids=["five_digits", "contains_letter", "fourteen_digits"],
)
def test_ut01_invalid_cnic_is_rejected_with_422(awaaz, bad):
    with pytest.raises(HTTPException) as exc:
        awaaz.validate_cnic(bad)
    assert exc.value.status_code == 422
