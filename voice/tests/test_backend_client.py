"""BackendClient against a fake backend (respx)."""

import json

import httpx
import pytest

from app.backend_client import BackendHTTPError, BackendUnavailable

PHONE = "9848012345"


async def test_token_header_sent_and_phone_only_in_body(api, backend):
    route = api.post("/appointments/lookup").mock(return_value=httpx.Response(200, json=[]))
    assert await backend.lookup_appointments(PHONE) == []
    req = route.calls.last.request
    assert req.headers["X-Service-Token"] == "tok"
    assert PHONE not in str(req.url)
    assert PHONE in req.content.decode()


async def test_create_appointment_body_and_no_phone_in_url(api, backend):
    route = api.post("/appointments").mock(return_value=httpx.Response(201, json={"id": 1}))
    await backend.create_appointment(57, PHONE, "Ravi", "call-1")
    req = route.calls.last.request
    assert PHONE not in str(req.url)
    assert json.loads(req.content) == {
        "slot_id": 57,
        "phone": PHONE,
        "patient_name": "Ravi",
        "call_id": "call-1",
    }


async def test_cancel_uses_post_with_phone_in_body(api, backend):
    route = api.post("/appointments/12/cancel").mock(return_value=httpx.Response(200, json={"id": 12}))
    await backend.cancel_appointment(12, PHONE)
    assert PHONE not in str(route.calls.last.request.url)
    assert json.loads(route.calls.last.request.content) == {"phone": PHONE}


async def test_open_slots_query(api, backend):
    route = api.get("/slots").mock(return_value=httpx.Response(200, json=[]))
    await backend.list_open_slots(speciality="Cardiology", date="2026-12-02", doctor_id=2)
    q = dict(route.calls.last.request.url.params)
    assert q == {"status": "open", "speciality": "Cardiology", "date": "2026-12-02", "doctor_id": "2"}


async def test_ask_uses_parent_child_top_k_3(api, backend):
    route = api.post("/ask").mock(return_value=httpx.Response(200, json={"answer": "x"}))
    await backend.ask("visiting hours?")
    assert json.loads(route.calls.last.request.content) == {
        "question": "visiting hours?",
        "mode": "parent_child",
        "top_k": 3,
    }


async def test_call_log_endpoints(api, backend):
    api.post("/voice/calls").mock(return_value=httpx.Response(201, json={"id": "c"}))
    patch = api.patch("/voice/calls/c").mock(return_value=httpx.Response(200, json={"id": "c"}))
    await backend.create_call("c", "2026-11-28T10:00:00Z")
    await backend.finish_call("c", {"outcome": "info_only"})
    assert patch.called


@pytest.mark.parametrize("status", [401, 403, 404, 409, 422, 500])
async def test_http_errors_carry_status(api, backend, status):
    api.post("/appointments").mock(return_value=httpx.Response(status, json={"detail": "x"}))
    with pytest.raises(BackendHTTPError) as exc:
        await backend.create_appointment(1, PHONE, None, None)
    assert exc.value.status_code == status


async def test_network_error_becomes_unavailable(api, backend):
    api.get("/doctors").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(BackendUnavailable):
        await backend.list_doctors()


async def test_timeout_becomes_unavailable(api, backend):
    api.get("/doctors").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(BackendUnavailable):
        await backend.list_doctors()
