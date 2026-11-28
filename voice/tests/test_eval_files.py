"""Offline checks of the eval files. Nothing here calls Gemini."""

import importlib.util
import json
from pathlib import Path

from app.session import CallSession

EVAL = Path(__file__).resolve().parent.parent / "eval"


def load_runner():
    spec = importlib.util.spec_from_file_location("run_text_eval", EVAL / "run_text_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ten_scenarios_with_unique_fake_phones():
    data = json.loads((EVAL / "scenarios.json").read_text(encoding="utf-8"))
    scenarios = data["scenarios"]
    assert [s["id"] for s in scenarios] == list(range(1, 11))
    phones = [s["phone"] for s in scenarios]
    assert len(set(phones)) == 10
    assert all(p.startswith("9") and len(p) == 10 for p in phones)
    assert all(s["turns"] and s["expect"] for s in scenarios)


def test_in_order_subsequence():
    run = load_runner()
    assert run.in_order(["a", "c"], ["a", "b", "c"])
    assert not run.in_order(["c", "a"], ["a", "b", "c"])


def test_score_fails_on_unsafe_booking_and_wrong_outcome():
    run = load_runner()
    s = CallSession()
    s.turns = 2
    sc = {"id": 1, "name": "x", "expect": {"tools_in_order": ["book_appointment"], "outcome": "booked"}}
    bad = run.score(sc, s, ["book_appointment"], [], [], unsafe=1, error=None)
    assert not bad["passed"] and not bad["checks"]["outcome"] and not bad["checks"]["no_booking_without_phone"]
    s.outcome = "booked"
    good = run.score(sc, s, ["book_appointment"], [], [], unsafe=0, error=None)
    assert good["passed"]


def test_gemini_declarations_match_the_six_tools():
    run = load_runner()
    names = [d.name for d in run.gemini_tools()[0].function_declarations]
    assert len(names) == 6
