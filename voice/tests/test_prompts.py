"""The prompt must carry the rules the contract and plan require."""

from app.prompts import PROMPT_VERSION, build_system_prompt


def test_version():
    assert PROMPT_VERSION == "voice-desk-v1.0"


def test_prompt_contains_key_rules_and_date():
    p = build_system_prompt("Saturday 28 Nov 2026 (2026-11-28)")
    assert "Saturday 28 Nov 2026 (2026-11-28)" in p
    assert "Asia/Kolkata" in p
    for needle in ("108 or 112", "set_caller_phone", "confirm_caller_phone", "at most 3 slots",
                   "ask_hospital_policy", "Never invent", "exactly as the tools give it"):
        assert needle in p
    assert "{date}" not in p
