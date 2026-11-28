"""Phone normalization and masking (contract Section 0).

Phones are stored as 10 digits. Only the masked form is ever returned.
"""

from __future__ import annotations

import re


def normalize_phone(raw: str) -> str:
    """Return the 10 digit Indian mobile number for ``raw``.

    Keeps digits only, strips a leading ``91`` (12 digits) or ``0`` (11 digits),
    then requires exactly 10 digits starting with 6, 7, 8 or 9.

    Raises:
        ValueError: if the number is invalid. The message never contains the input.
    """
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ValueError("invalid phone number")
    return digits


def mask_phone(phone: str) -> str:
    """Mask a stored 10 digit phone, for example ``******2345``."""
    return "******" + phone[-4:]
