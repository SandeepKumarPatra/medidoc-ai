"""Business logic for doctors, slots, appointments and voice call logs.

Privacy: full phone numbers are never logged and never returned. The audit_log
row for a write stores metadata only (endpoint, count of masked PII, latency).
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.appointments.models import Appointment, Doctor, Slot, VoiceCall
from backend.app.appointments.phone import mask_phone, normalize_phone
from backend.app.appointments.schemas import (
    AppointmentOut,
    BookResponse,
    CancelResponse,
    DoctorOut,
    LookupItem,
    SlotOut,
    VoiceCallStats,
    VoiceCallUpdate,
)
from backend.app.db.models import AuditLog

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
MAX_SLOTS = 50

SLOT_TAKEN = "Slot is already booked."


def _now() -> datetime:
    """Current UTC time (separate function so it is easy to read and patch)."""
    return datetime.now(timezone.utc)


def _clean_phone(raw: str) -> str:
    """Normalize a phone or raise 422 (message never echoes the input)."""
    try:
        return normalize_phone(raw)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Invalid phone number. Use a 10 digit Indian mobile number.",
        )


def _audit(db: Session, endpoint: str, t0: float) -> None:
    """Add a metadata-only audit_log row to the current transaction (no commit)."""
    db.add(
        AuditLog(
            endpoint=endpoint,
            document_id=None,
            pii_items_masked=1,  # the phone number
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            status="success",
        )
    )


# --- Reads ---

def list_doctors(db: Session, speciality: Optional[str] = None) -> List[DoctorOut]:
    """Return active doctors, optionally filtered by speciality (case-insensitive)."""
    stmt = select(Doctor).where(Doctor.active.is_(True)).order_by(Doctor.id)
    if speciality:
        stmt = stmt.where(func.lower(Doctor.speciality) == speciality.strip().lower())
    rows = db.execute(stmt).scalars().all()
    return [DoctorOut(id=d.id, name=d.name, speciality=d.speciality, room=d.room) for d in rows]


def list_slots(
    db: Session,
    doctor_id: Optional[int] = None,
    speciality: Optional[str] = None,
    day: Optional[date] = None,
    slot_status: Optional[str] = None,
) -> List[SlotOut]:
    """Return up to 50 future slots sorted by start time. Past slots never appear."""
    stmt = (
        select(Slot, Doctor)
        .join(Doctor, Slot.doctor_id == Doctor.id)
        .where(Slot.start_time > _now())
    )
    if doctor_id is not None:
        stmt = stmt.where(Slot.doctor_id == doctor_id)
    if speciality:
        stmt = stmt.where(func.lower(Doctor.speciality) == speciality.strip().lower())
    if slot_status:
        stmt = stmt.where(Slot.status == slot_status)
    if day is not None:
        start = datetime.combine(day, dtime.min, tzinfo=IST).astimezone(timezone.utc)
        end = datetime.combine(day + timedelta(days=1), dtime.min, tzinfo=IST).astimezone(timezone.utc)
        stmt = stmt.where(Slot.start_time >= start, Slot.start_time < end)
    stmt = stmt.order_by(Slot.start_time, Slot.id).limit(MAX_SLOTS)
    return [
        SlotOut(
            id=s.id,
            doctor_id=s.doctor_id,
            doctor_name=d.name,
            speciality=d.speciality,
            start_time=s.start_time,
            end_time=s.end_time,
            status=s.status,
        )
        for s, d in db.execute(stmt).all()
    ]


def list_appointments(
    db: Session, appt_status: Optional[str] = None, limit: int = 50
) -> List[AppointmentOut]:
    """Return appointments newest first with the phone masked."""
    stmt = (
        select(Appointment, Slot, Doctor)
        .join(Slot, Appointment.slot_id == Slot.id)
        .join(Doctor, Slot.doctor_id == Doctor.id)
    )
    if appt_status:
        stmt = stmt.where(Appointment.status == appt_status)
    stmt = stmt.order_by(Appointment.created_at.desc(), Appointment.id.desc()).limit(limit)
    return [
        AppointmentOut(
            id=a.id,
            doctor_name=d.name,
            speciality=d.speciality,
            start_time=s.start_time,
            status=a.status,
            phone_masked=mask_phone(a.patient_phone),
            created_at=a.created_at,
            cancelled_at=a.cancelled_at,
        )
        for a, s, d in db.execute(stmt).all()
    ]


def lookup_active(db: Session, raw_phone: str) -> List[LookupItem]:
    """Return future booked appointments for a phone, sorted by start time."""
    phone = _clean_phone(raw_phone)
    stmt = (
        select(Appointment, Slot, Doctor)
        .join(Slot, Appointment.slot_id == Slot.id)
        .join(Doctor, Slot.doctor_id == Doctor.id)
        .where(
            Appointment.patient_phone == phone,
            Appointment.status == "booked",
            Slot.start_time > _now(),
        )
        .order_by(Slot.start_time, Appointment.id)
    )
    return [
        LookupItem(
            id=a.id,
            doctor_name=d.name,
            speciality=d.speciality,
            start_time=s.start_time,
            status=a.status,
            phone_masked=mask_phone(a.patient_phone),
        )
        for a, s, d in db.execute(stmt).all()
    ]


# --- Writes ---

def book_appointment(
    db: Session,
    slot_id: int,
    raw_phone: str,
    patient_name: Optional[str],
    call_id: Optional[uuid.UUID],
) -> BookResponse:
    """Book a slot. Locks the slot row; the partial unique index is the backstop."""
    t0 = time.perf_counter()
    phone = _clean_phone(raw_phone)
    try:
        slot = db.execute(
            select(Slot).where(Slot.id == slot_id).with_for_update()
        ).scalar_one_or_none()
        if slot is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slot not found.")
        if slot.status == "booked":
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=SLOT_TAKEN)
        if slot.start_time <= _now():
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail="Slot start time is in the past.",
            )
        doctor = db.get(Doctor, slot.doctor_id)
        appt = Appointment(
            slot_id=slot.id,
            patient_phone=phone,
            patient_name=patient_name,
            status="booked",
            call_id=call_id,
            created_at=_now(),
        )
        db.add(appt)
        slot.status = "booked"
        _audit(db, "/appointments", t0)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=SLOT_TAKEN)
    logger.info("Appointment booked: id=%s slot_id=%s", appt.id, slot_id)
    return BookResponse(
        id=appt.id,
        doctor_name=doctor.name,
        speciality=doctor.speciality,
        start_time=slot.start_time,
        phone_masked=mask_phone(phone),
    )


def cancel_appointment(db: Session, appointment_id: int, raw_phone: str) -> CancelResponse:
    """Cancel a booked appointment (phone must match) and reopen its slot."""
    t0 = time.perf_counter()
    phone = _clean_phone(raw_phone)
    appt = db.execute(
        select(Appointment).where(Appointment.id == appointment_id).with_for_update()
    ).scalar_one_or_none()
    if appt is None:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")
    if appt.patient_phone != phone:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Phone does not match this appointment.",
        )
    if appt.status == "cancelled":
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Appointment is already cancelled."
        )
    slot = db.execute(select(Slot).where(Slot.id == appt.slot_id).with_for_update()).scalar_one()
    appt.status = "cancelled"
    appt.cancelled_at = _now()
    slot.status = "open"
    _audit(db, "/appointments/cancel", t0)
    db.commit()
    logger.info("Appointment cancelled: id=%s", appointment_id)
    return CancelResponse(id=appt.id, status="cancelled", cancelled_at=appt.cancelled_at)


# --- Voice calls (metadata only) ---

def create_call(db: Session, call_id: uuid.UUID, started_at: datetime) -> uuid.UUID:
    """Insert a voice_calls row. 409 if the id already exists."""
    if db.get(VoiceCall, call_id) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Call already exists.")
    db.add(VoiceCall(id=call_id, started_at=started_at))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Call already exists.")
    return call_id


def update_call(db: Session, call_id: uuid.UUID, body: VoiceCallUpdate) -> VoiceCall:
    """Set the end-of-call metadata. 404 if the call does not exist."""
    call = db.get(VoiceCall, call_id)
    if call is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found.")
    call.ended_at = body.ended_at
    call.duration_ms = body.duration_ms
    call.turns = body.turns
    call.tools_used = body.tools_used
    call.outcome = body.outcome
    call.avg_llm_ms = body.avg_llm_ms
    call.avg_tts_ms = body.avg_tts_ms
    db.commit()
    return call


def call_stats(db: Session) -> VoiceCallStats:
    """Aggregate call counts, outcomes and average duration."""
    total = db.execute(select(func.count(VoiceCall.id))).scalar() or 0
    if total == 0:
        return VoiceCallStats()
    rows = db.execute(
        select(VoiceCall.outcome, func.count(VoiceCall.id))
        .where(VoiceCall.outcome.is_not(None))
        .group_by(VoiceCall.outcome)
    ).all()
    outcomes: Dict[str, int] = {str(o): int(c) for o, c in rows}
    avg = db.execute(select(func.avg(VoiceCall.duration_ms))).scalar()
    return VoiceCallStats(
        total_calls=int(total),
        bookings=outcomes.get("booked", 0),
        cancellations=outcomes.get("cancelled", 0),
        avg_duration_ms=int(round(float(avg))) if avg is not None else 0,
        outcomes=outcomes,
    )
