"""CallSession: phone confirmation state and the outcome rule."""

from datetime import timedelta

from app.session import CallSession


def test_pending_then_confirm():
    s = CallSession()
    assert s.set_pending("+91 98480 12345") == "9848012345"
    assert not s.phone_confirmed
    assert s.confirm(True)
    assert s.phone_confirmed and s.confirmed_phone == "9848012345"


def test_invalid_phone_keeps_previous_pending():
    s = CallSession()
    s.set_pending("9848012345")
    assert s.set_pending("12345") is None
    assert s.pending_phone == "9848012345"


def test_confirm_without_pending_does_nothing():
    s = CallSession()
    assert s.confirm(True) is False
    assert not s.phone_confirmed


def test_reject_clears_both():
    s = CallSession()
    s.set_pending("9848012345")
    s.confirm(True)
    assert s.confirm(False)
    assert s.pending_phone is None and s.confirmed_phone is None


def test_record_tool_counts():
    s = CallSession()
    s.record_tool("book_appointment")
    s.record_tool("book_appointment")
    assert s.tools_used == {"book_appointment": 2}


def test_outcome_abandoned_when_no_caller_turns():
    assert CallSession().final_outcome() == "abandoned"


def test_outcome_info_only_when_caller_spoke():
    s = CallSession()
    s.turns = 3
    assert s.final_outcome() == "info_only"


def test_outcome_latest_successful_action_wins():
    s = CallSession()
    s.turns = 5
    s.outcome = "booked"
    assert s.final_outcome() == "booked"
    s.outcome = "cancelled"
    assert s.final_outcome() == "cancelled"


def test_outcome_error_beats_everything():
    s = CallSession()
    s.turns = 2
    s.outcome = "booked"
    s.errored = True
    assert s.final_outcome() == "error"


def test_summary_is_metadata_only():
    s = CallSession()
    s.turns = 2
    s.record_tool("check_doctor_availability")
    s.llm_ms += [800, 1000]
    s.tts_ms.append(300)
    s.set_pending("9848012345")
    body = s.summary(s.started_at + timedelta(seconds=90))
    assert body["duration_ms"] == 90000
    assert body["turns"] == 2
    assert body["outcome"] == "info_only"
    assert body["avg_llm_ms"] == 900 and body["avg_tts_ms"] == 300
    assert body["tools_used"] == {"check_doctor_availability": 1}
    assert "9848012345" not in str(body)
    assert body["ended_at"].endswith("Z")
