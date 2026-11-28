"""Idempotent synthetic seed for doctors and future slots.

Run: python -m backend.app.appointments.seed

Only missing future slots are inserted (ON CONFLICT DO NOTHING). Existing slots
and appointments are never deleted or changed. About 30% of the newly inserted
slots are pre-booked with synthetic phone numbers.
"""

from __future__ import annotations

import logging
import random
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.app.appointments.models import Appointment, Doctor, Slot

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
DAYS = 7
SLOT_MINUTES = 30
PREBOOKED_FRACTION = 0.3

# Synthetic doctors only: (name, speciality, room)
DOCTORS = [
    ("Dr. Asha Rao", "General Medicine", "101"),
    ("Dr. Vikram Nair", "Cardiology", "204"),
    ("Dr. Meera Iyer", "Pediatrics", "110"),
    ("Dr. Rohan Mehta", "Orthopedics", "305"),
    ("Dr. Kavya Reddy", "Dermatology", "212"),
    ("Dr. Sanjay Kulkarni", "ENT", "118"),
]

# Working windows in IST: (start hour, end hour)
WINDOWS = [(9, 13), (14, 17)]


def _slot_times(now: datetime) -> list[tuple[datetime, datetime]]:
    """All future (start, end) pairs in UTC for today and the next 6 days, Mon-Sat."""
    today = now.astimezone(IST).date()
    out: list[tuple[datetime, datetime]] = []
    for offset in range(DAYS):
        day = today + timedelta(days=offset)
        if day.weekday() == 6:  # Sunday
            continue
        for start_h, end_h in WINDOWS:
            t = datetime.combine(day, dtime(start_h), tzinfo=IST)
            window_end = datetime.combine(day, dtime(end_h), tzinfo=IST)
            while t < window_end:
                nxt = t + timedelta(minutes=SLOT_MINUTES)
                if t.astimezone(timezone.utc) > now:
                    out.append((t.astimezone(timezone.utc), nxt.astimezone(timezone.utc)))
                t = nxt
    return out


def seed(db: Session, now: Optional[datetime] = None, rng_seed: int = 9) -> dict[str, int]:
    """Insert missing doctors and future slots. Safe to run repeatedly.

    Returns counts: doctors_added, slots_added, prebooked.
    """
    now = now or datetime.now(timezone.utc)
    rng = random.Random(rng_seed)

    doctors_added = 0
    doctors: list[Doctor] = []
    for name, speciality, room in DOCTORS:
        doc = db.execute(select(Doctor).where(Doctor.name == name)).scalar_one_or_none()
        if doc is None:
            doc = Doctor(name=name, speciality=speciality, room=room, active=True)
            db.add(doc)
            db.flush()
            doctors_added += 1
        doctors.append(doc)

    times = _slot_times(now)
    new_slot_ids: list[int] = []
    for doc in doctors:
        rows = [
            {"doctor_id": doc.id, "start_time": s, "end_time": e, "status": "open"}
            for s, e in times
        ]
        if not rows:
            continue
        stmt = (
            pg_insert(Slot)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["doctor_id", "start_time"])
            .returning(Slot.id)
        )
        new_slot_ids.extend(db.execute(stmt).scalars().all())

    # Pre-book ~30% of the slots inserted just now (never existing ones).
    prebooked = 0
    for slot_id in new_slot_ids:
        if rng.random() < PREBOOKED_FRACTION:
            phone = f"9{rng.randrange(10**9):09d}"  # synthetic number
            db.add(
                Appointment(
                    slot_id=slot_id,
                    patient_phone=phone,
                    patient_name=None,
                    status="booked",
                    created_at=now,
                )
            )
            db.execute(Slot.__table__.update().where(Slot.id == slot_id).values(status="booked"))
            prebooked += 1

    db.commit()
    result = {
        "doctors_added": doctors_added,
        "slots_added": len(new_slot_ids),
        "prebooked": prebooked,
    }
    logger.info("Appointments seed done: %s", result)
    return result


if __name__ == "__main__":
    from backend.app.db.init_db import init_db
    from backend.app.db.session import SessionLocal

    logging.basicConfig(level=logging.INFO)
    init_db()
    with SessionLocal() as session:
        print(seed(session))
