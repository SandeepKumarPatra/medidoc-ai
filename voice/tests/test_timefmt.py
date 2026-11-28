"""Weekday and time are formatted in code, Asia/Kolkata."""

from datetime import datetime, timezone

from app.timefmt import spoken_datetime, today_with_weekday


def test_utc_to_kolkata_with_weekday():
    # 05:00 UTC is 10:30 IST on Wednesday 2 Dec 2026
    assert spoken_datetime("2026-12-02T05:00:00Z") == "Wednesday 2 Dec, 10:30 AM"


def test_afternoon_is_pm_and_noon_is_12():
    assert spoken_datetime("2026-12-02T08:30:00Z") == "Wednesday 2 Dec, 2:00 PM"
    assert spoken_datetime("2026-12-02T06:30:00Z") == "Wednesday 2 Dec, 12:00 PM"


def test_date_changes_across_midnight_in_ist():
    # 20:00 UTC on 1 Dec is 01:30 IST on 2 Dec
    assert spoken_datetime("2026-12-01T20:00:00Z") == "Wednesday 2 Dec, 1:30 AM"


def test_offset_input_is_accepted():
    assert spoken_datetime("2026-12-02T10:30:00+05:30") == "Wednesday 2 Dec, 10:30 AM"


def test_today_with_weekday():
    now = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)  # already 29 Nov in IST
    assert today_with_weekday(now) == "Sunday 29 Nov 2026 (2026-11-29)"
