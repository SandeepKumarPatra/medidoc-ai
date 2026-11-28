"""Tests for the Phase 9 appointments and voice call log API (synthetic data only)."""

from __future__ import annotations

import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from backend.app.appointments import seed as seed_module
from backend.app.appointments.models import Appointment, Doctor, Slot
from backend.app.appointments.phone import mask_phone, normalize_phone
from backend.app.db.models import AuditLog
from backend.app.main import app

TOKEN = "test-service-token"
HEADERS = {"X-Service-Token": TOKEN}
PHONE = "9848012345"
OTHER_PHONE = "9876543210"


@pytest.fixture(autouse=True)
def _clean(db, monkeypatch):
    """Set the service token and empty the Phase 9 tables before each test."""
    monkeypatch.setenv("VOICE_SERVICE_TOKEN", TOKEN)
    db.execute(text("TRUNCATE appointments, slots, doctors, voice_calls RESTART IDENTITY CASCADE"))
    db.commit()
    yield


def _make_doctor(db, name="Dr. Test One", speciality="Cardiology", room="1", active=True) -> Doctor:
    doc = Doctor(name=name, speciality=speciality, room=room, active=active)
    db.add(doc)
    db.commit()
    return doc


def _make_slot(db, doctor, hours=24, status="open") -> Slot:
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=hours)
    slot = Slot(
        doctor_id=doctor.id,
        start_time=start,
        end_time=start + timedelta(minutes=30),
        status=status,
    )
    db.add(slot)
    db.commit()
    return slot


def _book(client, slot_id, phone=PHONE, **extra):
    body = {"slot_id": slot_id, "phone": phone, **extra}
    return client.post("/appointments", json=body, headers=HEADERS)


# --- phone ---

def test_phone_normalization():
    assert normalize_phone("+91 98480 12345") == PHONE
    assert normalize_phone("098480-12345") == PHONE
    assert normalize_phone(PHONE) == PHONE
    for bad in ["12345", "5848012345", "", "abcdefghij"]:
        with pytest.raises(ValueError):
            normalize_phone(bad)
    assert mask_phone(PHONE) == "******2345"


# --- doctors and slots ---

def test_list_doctors_active_and_filter(client, db):
    _make_doctor(db, "Dr. A", "Cardiology")
    _make_doctor(db, "Dr. B", "ENT")
    _make_doctor(db, "Dr. C", "Cardiology", active=False)
    all_docs = client.get("/doctors").json()
    assert {d["name"] for d in all_docs} == {"Dr. A", "Dr. B"}
    assert set(all_docs[0]) == {"id", "name", "speciality", "room"}
    cardio = client.get("/doctors", params={"speciality": "cardiology"}).json()
    assert [d["name"] for d in cardio] == ["Dr. A"]


def test_slots_filters_and_future_only(client, db):
    d1 = _make_doctor(db, "Dr. A", "Cardiology")
    d2 = _make_doctor(db, "Dr. B", "ENT")
    s_open = _make_slot(db, d1, hours=24)
    s_booked = _make_slot(db, d1, hours=26, status="booked")
    _make_slot(db, d2, hours=25)
    _make_slot(db, d1, hours=-5)  # past, must never appear

    rows = client.get("/slots").json()
    assert len(rows) == 3
    assert [r["start_time"] for r in rows] == sorted(r["start_time"] for r in rows)
    assert rows[0]["start_time"].endswith("Z")
    assert set(rows[0]) == {
        "id", "doctor_id", "doctor_name", "speciality", "start_time", "end_time", "status"
    }

    by_doc = client.get("/slots", params={"doctor_id": d2.id}).json()
    assert len(by_doc) == 1 and by_doc[0]["doctor_name"] == "Dr. B"
    by_spec = client.get("/slots", params={"speciality": "CARDIOLOGY"}).json()
    assert {r["id"] for r in by_spec} == {s_open.id, s_booked.id}
    only_open = client.get("/slots", params={"status": "open", "doctor_id": d1.id}).json()
    assert [r["id"] for r in only_open] == [s_open.id]

    day = s_open.start_time.astimezone(seed_module.IST).date().isoformat()
    by_day = client.get("/slots", params={"date": day}).json()
    assert s_open.id in {r["id"] for r in by_day}

    # Past slots stay hidden even when filtered explicitly.
    past_day = (datetime.now(timezone.utc) - timedelta(hours=5)).astimezone(seed_module.IST)
    past = client.get("/slots", params={"date": past_day.date().isoformat(), "doctor_id": d1.id}).json()
    assert all(
        datetime.fromisoformat(r["start_time"].replace("Z", "+00:00")) > datetime.now(timezone.utc)
        for r in past
    )


def test_slots_validation_and_limit(client, db):
    assert client.get("/slots", params={"date": "02-12-2026"}).status_code == 422
    assert client.get("/slots", params={"status": "weird"}).status_code == 422
    doc = _make_doctor(db)
    for i in range(55):
        _make_slot(db, doc, hours=1 + i)
    assert len(client.get("/slots").json()) == 50


# --- booking ---

def test_book_open_slot_201(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    call_id = str(uuid.uuid4())
    resp = _book(client, slot.id, "+91 98480 12345", patient_name="Ravi", call_id=call_id)
    assert resp.status_code == 201
    body = resp.json()
    assert set(body) == {"id", "doctor_name", "speciality", "start_time", "phone_masked"}
    assert body["phone_masked"] == "******2345"
    assert body["doctor_name"] == doc.name

    db.expire_all()
    assert db.get(Slot, slot.id).status == "booked"
    appt = db.get(Appointment, body["id"])
    assert appt.patient_phone == PHONE and appt.status == "booked"
    assert str(appt.call_id) == call_id


def test_book_writes_audit_row_without_phone(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    before = db.execute(select(AuditLog).where(AuditLog.endpoint == "/appointments")).scalars().all()
    assert _book(client, slot.id).status_code == 201
    db.expire_all()
    rows = db.execute(select(AuditLog).where(AuditLog.endpoint == "/appointments")).scalars().all()
    assert len(rows) == len(before) + 1
    assert rows[-1].pii_items_masked == 1 and rows[-1].status == "success"


def test_appointment_audit_rows_contain_no_phone_digits(client, db):
    """Book and cancel with a spoken-style phone; no audit column may hold phone digits."""
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    spoken = "+91 98480 12345"
    created = _book(client, slot.id, phone=spoken)
    assert created.status_code == 201
    appt_id = created.json()["id"]
    cancelled = client.post(f"/appointments/{appt_id}/cancel", json={"phone": spoken}, headers=HEADERS)
    assert cancelled.status_code == 200
    db.expire_all()
    rows = db.execute(
        select(AuditLog).where(AuditLog.endpoint.in_(["/appointments", "/appointments/cancel"]))
    ).scalars().all()
    assert rows
    for row in rows:
        for col in AuditLog.__table__.columns:
            value = getattr(row, col.name)
            if isinstance(value, str):
                assert PHONE not in value and "98480" not in value and "12345" not in value
                assert not re.search(r"\d{5,}", value), f"digit run in audit column {col.name}"


def test_book_same_slot_twice_409(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    assert _book(client, slot.id).status_code == 201
    second = _book(client, slot.id, OTHER_PHONE)
    assert second.status_code == 409
    assert "detail" in second.json()


def test_concurrent_booking_one_wins(db):
    doc = _make_doctor(db)
    slot_id = _make_slot(db, doc).id
    barrier = threading.Barrier(2)

    def attempt(phone: str) -> int:
        c = TestClient(app)  # no lifespan, one client per thread
        barrier.wait()
        return _book(c, slot_id, phone).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(attempt, [PHONE, OTHER_PHONE]))
    assert results == [201, 409]
    count = db.execute(
        select(Appointment).where(Appointment.slot_id == slot_id, Appointment.status == "booked")
    ).scalars().all()
    assert len(count) == 1


def test_unique_index_race_returns_409(db, client, monkeypatch):
    """If the slot status check is bypassed, the partial unique index still gives 409."""
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    assert _book(client, slot.id).status_code == 201
    # Simulate a stale read: put the slot back to 'open' without cancelling.
    db.execute(text("UPDATE slots SET status='open' WHERE id=:i"), {"i": slot.id})
    db.commit()
    resp = _book(client, slot.id, OTHER_PHONE)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Slot is already booked."


def test_book_requires_token(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    body = {"slot_id": slot.id, "phone": PHONE}
    assert client.post("/appointments", json=body).status_code == 401
    assert client.post("/appointments", json=body, headers={"X-Service-Token": "bad"}).status_code == 401


def test_token_unset_rejects_everything(client, db, monkeypatch):
    monkeypatch.delenv("VOICE_SERVICE_TOKEN", raising=False)
    resp = client.post("/appointments/lookup", json={"phone": PHONE}, headers={"X-Service-Token": ""})
    assert resp.status_code == 401


def test_book_invalid_phone_422(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    resp = _book(client, slot.id, "5848012345")
    assert resp.status_code == 422
    assert "5848012345" not in resp.text


def test_book_past_slot_422(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc, hours=-2)
    assert _book(client, slot.id).status_code == 422


def test_book_unknown_slot_404(client, db):
    assert _book(client, 99999).status_code == 404


def test_validation_error_does_not_echo_phone(client):
    resp = client.post("/appointments", json={"phone": PHONE}, headers=HEADERS)  # slot_id missing
    assert resp.status_code == 422
    assert PHONE not in resp.text


# --- cancel ---

def _booked(client, db, hours=24):
    doc = _make_doctor(db, name=f"Dr. {uuid.uuid4().hex[:6]}")
    slot = _make_slot(db, doc, hours=hours)
    resp = _book(client, slot.id)
    assert resp.status_code == 201
    return slot, resp.json()["id"]


def test_cancel_reopens_slot_and_allows_rebook(client, db):
    slot, appt_id = _booked(client, db)
    resp = client.post(f"/appointments/{appt_id}/cancel", json={"phone": "+91 98480 12345"}, headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == appt_id and body["status"] == "cancelled" and body["cancelled_at"].endswith("Z")
    db.expire_all()
    assert db.get(Slot, slot.id).status == "open"
    assert _book(client, slot.id, OTHER_PHONE).status_code == 201


def test_cancel_wrong_phone_403(client, db):
    slot, appt_id = _booked(client, db)
    resp = client.post(f"/appointments/{appt_id}/cancel", json={"phone": OTHER_PHONE}, headers=HEADERS)
    assert resp.status_code == 403
    db.expire_all()
    assert db.get(Slot, slot.id).status == "booked"


def test_cancel_404_409_401_422(client, db):
    assert client.post("/appointments/99999/cancel", json={"phone": PHONE}, headers=HEADERS).status_code == 404
    _, appt_id = _booked(client, db)
    url = f"/appointments/{appt_id}/cancel"
    assert client.post(url, json={"phone": PHONE}).status_code == 401
    assert client.post(url, json={"phone": "123"}, headers=HEADERS).status_code == 422
    assert client.post(url, json={"phone": PHONE}, headers=HEADERS).status_code == 200
    assert client.post(url, json={"phone": PHONE}, headers=HEADERS).status_code == 409


def test_cancel_writes_audit_row(client, db):
    _, appt_id = _booked(client, db)
    client.post(f"/appointments/{appt_id}/cancel", json={"phone": PHONE}, headers=HEADERS)
    db.expire_all()
    rows = db.execute(select(AuditLog).where(AuditLog.endpoint == "/appointments/cancel")).scalars().all()
    assert rows and rows[-1].pii_items_masked == 1


# --- lookup and listing ---

def test_lookup_active_only(client, db):
    doc = _make_doctor(db)
    later = _make_slot(db, doc, hours=48)
    sooner = _make_slot(db, doc, hours=24)
    cancelled = _make_slot(db, doc, hours=30)
    other = _make_slot(db, doc, hours=36)
    ids = {}
    for name, slot, phone in [
        ("later", later, PHONE), ("sooner", sooner, PHONE),
        ("cancelled", cancelled, PHONE), ("other", other, OTHER_PHONE),
    ]:
        ids[name] = _book(client, slot.id, phone).json()["id"]
    client.post(f"/appointments/{ids['cancelled']}/cancel", json={"phone": PHONE}, headers=HEADERS)

    resp = client.post("/appointments/lookup", json={"phone": "+91 98480 12345"}, headers=HEADERS)
    assert resp.status_code == 200
    rows = resp.json()
    assert [r["id"] for r in rows] == [ids["sooner"], ids["later"]]
    assert set(rows[0]) == {"id", "doctor_name", "speciality", "start_time", "status", "phone_masked"}
    assert PHONE not in resp.text

    assert client.post("/appointments/lookup", json={"phone": "9000000000"}, headers=HEADERS).json() == []


def test_lookup_auth_and_validation(client):
    assert client.post("/appointments/lookup", json={"phone": PHONE}).status_code == 401
    assert client.post("/appointments/lookup", json={"phone": "12345"}, headers=HEADERS).status_code == 422
    assert client.post("/appointments/lookup", json={}, headers=HEADERS).status_code == 422
    assert client.get(f"/appointments/lookup?phone={PHONE}").status_code in (404, 405, 422)


def test_no_full_phone_in_any_response(client, db):
    doc = _make_doctor(db)
    slot = _make_slot(db, doc)
    other = _make_slot(db, doc, hours=30)
    responses = [_book(client, slot.id)]
    responses.append(_book(client, other.id))
    appt_id = responses[0].json()["id"]
    responses.append(client.post("/appointments/lookup", json={"phone": PHONE}, headers=HEADERS))
    responses.append(client.get("/appointments"))
    responses.append(client.get("/appointments", params={"status": "booked"}))
    responses.append(client.post(f"/appointments/{appt_id}/cancel", json={"phone": PHONE}, headers=HEADERS))
    responses.append(client.get("/appointments", params={"status": "cancelled"}))
    responses.append(client.get("/slots"))
    for r in responses:
        assert PHONE not in r.text and "98480 12345" not in r.text


def test_list_appointments_newest_first_and_filters(client, db):
    doc = _make_doctor(db)
    a = _book(client, _make_slot(db, doc, hours=24).id).json()["id"]
    b = _book(client, _make_slot(db, doc, hours=25).id).json()["id"]
    client.post(f"/appointments/{a}/cancel", json={"phone": PHONE}, headers=HEADERS)

    rows = client.get("/appointments").json()
    assert [r["id"] for r in rows] == [b, a]
    assert set(rows[0]) == {
        "id", "doctor_name", "speciality", "start_time", "status",
        "phone_masked", "created_at", "cancelled_at",
    }
    assert rows[0]["phone_masked"] == "******2345" and rows[0]["cancelled_at"] is None
    assert rows[1]["cancelled_at"].endswith("Z")
    assert [r["id"] for r in client.get("/appointments", params={"status": "cancelled"}).json()] == [a]
    assert len(client.get("/appointments", params={"limit": 1}).json()) == 1
    assert client.get("/appointments", params={"limit": 201}).status_code == 422
    assert client.get("/appointments", params={"status": "nope"}).status_code == 422


# --- seed ---

def _counts(db):
    db.expire_all()
    return (
        len(db.execute(select(Doctor)).scalars().all()),
        len(db.execute(select(Slot)).scalars().all()),
        len(db.execute(select(Appointment)).scalars().all()),
    )


def test_seed_idempotent(db):
    # Fixed Wednesday morning so Mon-Sat windows are predictable.
    now = datetime(2030, 1, 2, 0, 0, tzinfo=timezone.utc)
    first = seed_module.seed(db, now=now)
    assert first["doctors_added"] == 6 and first["slots_added"] > 0
    snapshot = _counts(db)
    assert snapshot[0] == 6
    assert snapshot[1] == first["slots_added"]
    assert first["slots_added"] % 6 == 0  # same slots for every doctor
    assert 0 < snapshot[2] < snapshot[1]

    second = seed_module.seed(db, now=now)
    assert second == {"doctors_added": 0, "slots_added": 0, "prebooked": 0}
    assert _counts(db) == snapshot


def test_seed_never_touches_slots_with_appointments(client, db):
    now = datetime(2030, 1, 2, 0, 0, tzinfo=timezone.utc)
    seed_module.seed(db, now=now)
    # Cancel one seeded appointment directly so we have a cancelled one, then reseed.
    booked = db.execute(select(Appointment)).scalars().all()
    cancelled_appt = booked[0]
    cancelled_appt.status = "cancelled"
    cancelled_appt.cancelled_at = now
    db.get(Slot, cancelled_appt.slot_id).status = "open"
    db.commit()

    def state():
        db.expire_all()
        slots = {
            s.id: (s.doctor_id, s.start_time, s.end_time, s.status)
            for s in db.execute(select(Slot)).scalars().all()
        }
        appts = {
            a.id: (a.slot_id, a.patient_phone, a.status, a.cancelled_at)
            for a in db.execute(select(Appointment)).scalars().all()
        }
        return slots, appts

    before = state()
    result = seed_module.seed(db, now=now)
    assert result["slots_added"] == 0
    assert state() == before

    # Later in time: new slots may be added, existing rows stay identical.
    seed_module.seed(db, now=now + timedelta(days=3))
    after_slots, after_appts = state()
    for sid, row in before[0].items():
        assert after_slots[sid] == row
    for aid, row in before[1].items():
        assert after_appts[aid] == row


def test_seed_only_future_slots(db):
    now = datetime(2030, 1, 2, 6, 0, tzinfo=timezone.utc)  # 11:30 IST
    seed_module.seed(db, now=now)
    db.expire_all()
    assert all(s.start_time > now for s in db.execute(select(Slot)).scalars().all())


# --- voice calls ---

def test_voice_call_create_patch_and_stats(client):
    empty = client.get("/voice/calls/stats").json()
    assert empty == {
        "total_calls": 0, "bookings": 0, "cancellations": 0, "avg_duration_ms": 0, "outcomes": {}
    }

    ids = [str(uuid.uuid4()) for _ in range(3)]
    for cid in ids:
        r = client.post(
            "/voice/calls", json={"id": cid, "started_at": "2026-11-28T10:00:00Z"}, headers=HEADERS
        )
        assert r.status_code == 201 and r.json() == {"id": cid}
    dup = client.post("/voice/calls", json={"id": ids[0], "started_at": "2026-11-28T10:00:00Z"}, headers=HEADERS)
    assert dup.status_code == 409

    def patch(cid, outcome, duration, **extra):
        return client.patch(
            f"/voice/calls/{cid}",
            json={
                "ended_at": "2026-11-28T10:02:30Z", "duration_ms": duration, "turns": 5,
                "tools_used": {"book_appointment": 1}, "outcome": outcome, **extra,
            },
            headers=HEADERS,
        )

    r = patch(ids[0], "booked", 100000, avg_llm_ms=800, avg_tts_ms=300)
    assert r.status_code == 200 and r.json() == {"id": ids[0], "outcome": "booked"}
    assert patch(ids[1], "cancelled", 50000).status_code == 200
    assert patch(ids[2], "info_only", 30000).status_code == 200

    stats = client.get("/voice/calls/stats").json()
    assert stats["total_calls"] == 3 and stats["bookings"] == 1 and stats["cancellations"] == 1
    assert stats["avg_duration_ms"] == 60000
    assert stats["outcomes"] == {"booked": 1, "cancelled": 1, "info_only": 1}


def test_voice_call_errors(client):
    cid = str(uuid.uuid4())
    body = {"id": cid, "started_at": "2026-11-28T10:00:00Z"}
    assert client.post("/voice/calls", json=body).status_code == 401
    assert client.post("/voice/calls", json={"id": "not-a-uuid"}, headers=HEADERS).status_code == 422
    patch_body = {
        "ended_at": "2026-11-28T10:02:30Z", "duration_ms": 1, "turns": 1,
        "tools_used": {}, "outcome": "booked",
    }
    assert client.patch(f"/voice/calls/{cid}", json=patch_body).status_code == 401
    assert client.patch(f"/voice/calls/{cid}", json=patch_body, headers=HEADERS).status_code == 404
    client.post("/voice/calls", json=body, headers=HEADERS)
    bad = {**patch_body, "outcome": "great"}
    assert client.patch(f"/voice/calls/{cid}", json=bad, headers=HEADERS).status_code == 422


def test_startup_seeds_appointments_and_survives_error(db, monkeypatch, caplog):
    import asyncio
    from backend.app import main as main_module

    class _DummyEmbedder:
        def embed_query(self, _q):
            return []

    class _DummyReranker:
        def predict(self, *_args, **_kwargs):
            return []

    monkeypatch.setattr(main_module, "init_db", lambda: None)
    monkeypatch.setattr(main_module, "get_embedder", lambda: _DummyEmbedder())
    monkeypatch.setattr(main_module, "get_cross_encoder", lambda: _DummyReranker())
    monkeypatch.setattr(main_module, "get_document_converter", lambda: None)

    async def _run_lifespan():
        async with main_module.lifespan(main_module.app):
            pass

    asyncio.run(_run_lifespan())

    docs, slots, appts = _counts(db)
    assert docs == 6 and slots > 0 and appts > 0

    def _boom(_db):
        raise RuntimeError("seed failure")

    monkeypatch.setattr(seed_module, "seed", _boom)
    with caplog.at_level("ERROR"):
        asyncio.run(_run_lifespan())
    assert any("Could not seed appointments on startup" in rec.message for rec in caplog.records)
