"""The 6 tools against a fake backend (respx). No real API calls."""

import json

import httpx

SLOT = {
    "id": 57,
    "doctor_id": 2,
    "doctor_name": "Dr. Vikram Nair",
    "speciality": "Cardiology",
    "start_time": "2026-12-02T05:00:00Z",
    "end_time": "2026-12-02T05:30:00Z",
    "status": "open",
}
APPT = {
    "id": 12,
    "doctor_name": "Dr. Vikram Nair",
    "speciality": "Cardiology",
    "start_time": "2026-12-02T05:00:00Z",
    "status": "booked",
    "phone_masked": "******2345",
}
NOT_REACHABLE = "The booking system is not reachable right now. Apologise and offer to try again."


# ---- set_caller_phone / confirm_caller_phone ------------------------------
async def test_set_phone_valid_returns_readback(tools, session):
    out = await tools.set_caller_phone("+91 98480 12345")
    assert "98480 12345" in out and "confirm_caller_phone" in out
    assert session.pending_phone == "9848012345"
    assert session.confirmed_phone is None


async def test_set_phone_invalid(tools, session):
    out = await tools.set_caller_phone("12345")
    assert out.startswith("That number is not valid.")
    assert session.pending_phone is None


async def test_confirm_without_pending(tools):
    assert await tools.confirm_caller_phone(True) == (
        "There is no number to confirm. Ask for the phone number first."
    )


async def test_confirm_true_and_false(tools, session):
    await tools.set_caller_phone("9848012345")
    assert await tools.confirm_caller_phone(True) == "Phone number confirmed."
    assert session.confirmed_phone == "9848012345"
    assert (await tools.confirm_caller_phone(False)).startswith("Number cleared.")
    assert session.pending_phone is None and session.confirmed_phone is None


async def test_confirm_accepts_string_boolean(tools, session):
    await tools.set_caller_phone("9848012345")
    await tools.confirm_caller_phone("true")
    assert session.phone_confirmed


# ---- refusals before confirmation (no backend call) ----------------------
async def test_book_refused_before_confirmation(tools, api, session):
    out = await tools.book_appointment(57)
    assert out == "Cannot book yet. Confirm the phone number first."
    assert len(api.calls) == 0
    assert session.outcome is None


async def test_book_refused_when_phone_only_pending(tools, api):
    await tools.set_caller_phone("9848012345")
    assert (await tools.book_appointment(57)).startswith("Cannot book yet.")
    assert len(api.calls) == 0


async def test_cancel_refused_before_confirmation(tools, api):
    assert await tools.cancel_appointment() == "Cannot cancel yet. Confirm the phone number first."
    assert await tools.cancel_appointment(12) == "Cannot cancel yet. Confirm the phone number first."
    assert len(api.calls) == 0


async def test_refused_tool_still_counts_and_emits_tool_started(tools, session, events):
    await tools.book_appointment(57)
    assert session.tools_used == {"book_appointment": 1}
    assert events.items == [("tool_started", {"name": "book_appointment"})]


async def test_book_refused_again_after_phone_rejected(tools, api):
    await tools.set_caller_phone("9848012345")
    await tools.confirm_caller_phone(True)
    await tools.confirm_caller_phone(False)
    assert (await tools.book_appointment(57)).startswith("Cannot book yet.")
    assert len(api.calls) == 0


# ---- check_doctor_availability -------------------------------------------
async def test_availability_returns_max_five_spoken_lines(tools, api, events):
    slots = [dict(SLOT, id=50 + i) for i in range(8)]
    route = api.get("/slots").mock(return_value=httpx.Response(200, json=slots))
    out = await tools.check_doctor_availability(speciality="Cardiology", date="2026-12-02")
    lines = out.splitlines()
    assert len(lines) == 5
    assert lines[0] == "Slot 50: Dr. Vikram Nair, Cardiology, Wednesday 2 Dec, 10:30 AM."
    q = dict(route.calls.last.request.url.params)
    assert q["status"] == "open" and q["speciality"] == "Cardiology" and q["date"] == "2026-12-02"
    assert events.names[0] == "tool_started"


async def test_availability_by_doctor_name_uses_doctor_id(tools, api):
    api.get("/doctors").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 1, "name": "Dr. Asha Rao", "speciality": "General Medicine", "room": "101"},
                {"id": 2, "name": "Dr. Vikram Nair", "speciality": "Cardiology", "room": "204"},
            ],
        )
    )
    route = api.get("/slots").mock(return_value=httpx.Response(200, json=[SLOT]))
    out = await tools.check_doctor_availability(doctor_name="vikram nair")
    assert out.startswith("Slot 57:")
    assert route.calls.last.request.url.params["doctor_id"] == "2"


async def test_availability_unknown_doctor(tools, api):
    api.get("/doctors").mock(return_value=httpx.Response(200, json=[]))
    out = await tools.check_doctor_availability(doctor_name="Dr. Nobody")
    assert out == "No doctor with that name. Ask the caller to choose a speciality instead."


async def test_availability_none_found(tools, api):
    api.get("/slots").mock(return_value=httpx.Response(200, json=[]))
    out = await tools.check_doctor_availability(speciality="ENT")
    assert out == "No open slots found for that request. Offer another day or speciality."


async def test_availability_bad_date_makes_no_call(tools, api):
    out = await tools.check_doctor_availability(date="next tuesday")
    assert out.startswith("That date is not valid.")
    assert len(api.calls) == 0


async def test_availability_backend_down(tools, api):
    api.get("/slots").mock(side_effect=httpx.ConnectError("down"))
    assert await tools.check_doctor_availability() == NOT_REACHABLE


async def test_availability_does_not_need_phone(tools, api):
    api.get("/slots").mock(return_value=httpx.Response(200, json=[SLOT]))
    assert (await tools.check_doctor_availability()).startswith("Slot 57")


# ---- book_appointment -----------------------------------------------------
async def test_book_success_emits_event_and_sets_outcome(tools, api, confirmed, events):
    created = {k: APPT[k] for k in ("id", "doctor_name", "speciality", "start_time", "phone_masked")}
    route = api.post("/appointments").mock(return_value=httpx.Response(201, json=created))
    out = await tools.book_appointment(57.0, "Ravi")
    assert out == (
        "Booked. Dr. Vikram Nair, Cardiology, Wednesday 2 Dec, 10:30 AM. "
        "Repeat the doctor, date and time to the caller."
    )
    body = json.loads(route.calls.last.request.content)
    assert body["slot_id"] == 57 and body["phone"] == "9848012345"
    assert body["call_id"] == confirmed.call_id and body["patient_name"] == "Ravi"
    assert ("booking_created", {
        "appointment_id": 12,
        "doctor_name": "Dr. Vikram Nair",
        "speciality": "Cardiology",
        "start_time": "2026-12-02T05:00:00Z",
    }) in events.items
    assert confirmed.outcome == "booked"


async def test_book_409_slot_taken(tools, api, confirmed, events):
    api.post("/appointments").mock(return_value=httpx.Response(409, json={"detail": "taken"}))
    out = await tools.book_appointment(57)
    assert out == "That slot was just taken. Say sorry and offer the next open slots."
    assert "booking_created" not in events.names
    assert confirmed.outcome is None


async def test_book_404_and_422(tools, api, confirmed):
    route = api.post("/appointments")
    route.mock(return_value=httpx.Response(404, json={"detail": "x"}))
    assert await tools.book_appointment(999) == "That slot does not exist. Check availability again."
    route.mock(return_value=httpx.Response(422, json={"detail": "x"}))
    assert (await tools.book_appointment(1)).startswith("That slot cannot be booked.")


async def test_book_500_and_network_error(tools, api, confirmed):
    route = api.post("/appointments")
    route.mock(return_value=httpx.Response(500))
    assert await tools.book_appointment(1) == NOT_REACHABLE
    route.mock(side_effect=httpx.ConnectError("down"))
    assert await tools.book_appointment(1) == NOT_REACHABLE
    assert confirmed.outcome is None


async def test_rebook_after_409(tools, api, confirmed):
    route = api.post("/appointments")
    route.mock(
        side_effect=[
            httpx.Response(409, json={"detail": "taken"}),
            httpx.Response(201, json={k: APPT[k] for k in ("id", "doctor_name", "speciality", "start_time")}),
        ]
    )
    assert "just taken" in await tools.book_appointment(57)
    assert (await tools.book_appointment(58)).startswith("Booked.")
    assert confirmed.outcome == "booked"


# ---- cancel_appointment ---------------------------------------------------
async def test_cancel_lookup_none(tools, api, confirmed):
    api.post("/appointments/lookup").mock(return_value=httpx.Response(200, json=[]))
    assert await tools.cancel_appointment() == "No active appointments found for this number."


async def test_cancel_lookup_one_asks_for_confirmation(tools, api, confirmed):
    route = api.post("/appointments/lookup").mock(return_value=httpx.Response(200, json=[APPT]))
    out = await tools.cancel_appointment()
    assert out == (
        "One appointment found: id 12, Dr. Vikram Nair, Cardiology, Wednesday 2 Dec, 10:30 AM. "
        "Ask the caller: Shall I cancel this? After a clear yes, call cancel_appointment "
        "again with appointment_id 12."
    )
    assert json.loads(route.calls.last.request.content) == {"phone": "9848012345"}
    assert confirmed.outcome is None


async def test_cancel_lookup_many_lists_all(tools, api, confirmed):
    second = dict(APPT, id=15, doctor_name="Dr. Asha Rao", speciality="General Medicine",
                  start_time="2026-12-03T09:00:00Z")
    api.post("/appointments/lookup").mock(return_value=httpx.Response(200, json=[APPT, second]))
    out = await tools.cancel_appointment()
    assert out.startswith("Several appointments found: id 12, Dr. Vikram Nair")
    assert "; id 15, Dr. Asha Rao, General Medicine, Thursday 3 Dec, 2:30 PM" in out
    assert out.endswith("Ask which one to cancel.")


async def test_multi_appointment_cancel_flow(tools, api, confirmed, events):
    """Two appointments: list, caller picks id 15, cancel only that one."""
    second = dict(APPT, id=15)
    api.post("/appointments/lookup").mock(return_value=httpx.Response(200, json=[APPT, second]))
    cancel15 = api.post("/appointments/15/cancel").mock(
        return_value=httpx.Response(200, json={"id": 15, "status": "cancelled"})
    )
    cancel12 = api.post("/appointments/12/cancel").mock(return_value=httpx.Response(200, json={}))
    assert (await tools.cancel_appointment()).startswith("Several appointments found")
    assert await tools.cancel_appointment(15) == "Appointment cancelled."
    assert cancel15.called and not cancel12.called
    assert ("booking_cancelled", {"appointment_id": 15}) in events.items
    assert confirmed.outcome == "cancelled"


async def test_cancel_error_codes(tools, api, confirmed, events):
    route = api.post("/appointments/12/cancel")
    route.mock(return_value=httpx.Response(403, json={"detail": "x"}))
    assert await tools.cancel_appointment(12) == "That appointment does not belong to this number."
    route.mock(return_value=httpx.Response(404, json={"detail": "x"}))
    assert await tools.cancel_appointment(12) == "Appointment not found."
    route.mock(return_value=httpx.Response(409, json={"detail": "x"}))
    assert await tools.cancel_appointment(12) == "That appointment is already cancelled."
    route.mock(side_effect=httpx.ConnectError("down"))
    assert await tools.cancel_appointment(12) == NOT_REACHABLE
    assert "booking_cancelled" not in events.names
    assert confirmed.outcome is None


async def test_cancel_lookup_backend_down(tools, api, confirmed):
    api.post("/appointments/lookup").mock(return_value=httpx.Response(500))
    assert await tools.cancel_appointment() == NOT_REACHABLE


# ---- ask_hospital_policy --------------------------------------------------
async def test_policy_answer_with_source(tools, api, session):
    data = {
        "answer": "Visitors are allowed from 4 PM to 6 PM [S1].",
        "sources": [{"document": "visitor_policy.pdf", "pages": "p. 3"}],
        "citations": [{"source_index": 1, "document": "visitor_policy.pdf", "pages": "p. 3"}],
    }
    api.post("/ask").mock(return_value=httpx.Response(200, json=data))
    out = await tools.ask_hospital_policy("ICU visiting hours?")
    assert out == "Answer: Visitors are allowed from 4 PM to 6 PM. Source: Visitor Policy, page 3."
    assert session.outcome is None  # policy never sets the outcome


async def test_policy_two_sources_max_and_page_range(tools, api):
    data = {
        "answer": "Yes.",
        "sources": [],
        "citations": [
            {"document": "icu_sop.pdf", "pages": "pp. 2-3"},
            {"document": "icu_sop.pdf", "pages": "pp. 2-3"},
            {"document": "visitor_policy.pdf", "pages": "p. 1"},
            {"document": "other.pdf", "pages": "p. 9"},
        ],
    }
    api.post("/ask").mock(return_value=httpx.Response(200, json=data))
    out = await tools.ask_hospital_policy("q")
    assert out == "Answer: Yes. Source: Icu Sop, pages 2 to 3; Visitor Policy, page 1."


async def test_policy_not_found(tools, api):
    data = {"answer": "The answer was not found in the provided hospital documentation.", "sources": []}
    api.post("/ask").mock(return_value=httpx.Response(200, json=data))
    out = await tools.ask_hospital_policy("parking fee?")
    assert out == (
        "The policy documents do not contain this information. Tell the caller you do not have it."
    )


async def test_policy_backend_down(tools, api):
    api.post("/ask").mock(return_value=httpx.Response(500))
    assert await tools.ask_hospital_policy("q") == NOT_REACHABLE


async def test_policy_needs_no_phone(tools, api):
    api.post("/ask").mock(return_value=httpx.Response(200, json={"answer": "x", "sources": []}))
    assert (await tools.ask_hospital_policy("q")).startswith("The policy documents")


# ---- schemas --------------------------------------------------------------
async def test_schema_names_and_handler_dispatch(tools, api):
    from app.tools import TOOL_NAMES, build_tool_schemas

    schema = build_tool_schemas(tools)
    names = [s.name for s in schema.standard_tools]
    assert tuple(names) == TOOL_NAMES

    results = []

    class Params:
        arguments = {"phone": "9848012345"}

        async def result_callback(self, text):
            results.append(text)

    handler = next(s for s in schema.standard_tools if s.name == "set_caller_phone").handler
    await handler(Params())
    assert "98480 12345" in results[0]


async def test_handler_unhandled_error_marks_session_errored(tools, session):
    from app.tools import build_tool_schemas

    async def boom(**_):
        raise RuntimeError("x")

    tools.ask_hospital_policy = boom  # type: ignore[assignment]
    schema = build_tool_schemas(tools)
    results = []

    class Params:
        arguments = {"question": "q"}

        async def result_callback(self, text):
            results.append(text)

    handler = next(s for s in schema.standard_tools if s.name == "ask_hospital_policy").handler
    await handler(Params())
    assert session.errored and session.final_outcome() == "error"
    assert results and "not reachable" in results[0]
