"""Phone number rules for the voice agent (contract Section 0).

Same rule as the backend: digits only, strip +91 or a leading 0, then it
must be a 10 digit Indian mobile number starting with 6-9.
"""

from __future__ import annotations


def normalize_phone(raw: str) -> str | None:
    """Return the 10 digit number, or None if the input is not valid.

    Examples: "+91 98480 12345" -> "9848012345", "12345" -> None.
    """
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        return None
    return digits


def readback(phone: str) -> str:
    """Format a normalized number as two groups of five: "98480 12345"."""
    return f"{phone[:5]} {phone[5:]}"
