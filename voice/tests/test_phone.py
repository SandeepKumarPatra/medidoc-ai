"""Phone rules from contract Section 0."""

import pytest

from app.phone import normalize_phone, readback


@pytest.mark.parametrize(
    "raw",
    ["+91 98480 12345", "098480-12345", "9848012345", "91 9848012345", " 98480 12345 "],
)
def test_valid_numbers_normalize_to_ten_digits(raw):
    assert normalize_phone(raw) == "9848012345"


@pytest.mark.parametrize(
    "raw",
    ["12345", "5848012345", "", "abcdefghij", "98480123456", "+1 98480 12345", "0984801234"],
)
def test_invalid_numbers_return_none(raw):
    assert normalize_phone(raw) is None


def test_none_input_is_invalid():
    assert normalize_phone(None) is None  # type: ignore[arg-type]


def test_readback_two_groups_of_five():
    assert readback("9848012345") == "98480 12345"
