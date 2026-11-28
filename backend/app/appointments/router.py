"""REST endpoints for doctors, slots, appointments and voice call logs (contract Section 2)."""

from __future__ import annotations

import hmac
import os
import uuid
from datetime import date
from typing import Callable, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from backend.app.appointments import service
from backend.app.appointments.schemas import (
    AppointmentOut,
    BookRequest,
    BookResponse,
    CancelResponse,
    DoctorOut,
    LookupItem,
    PhoneRequest,
    SlotOut,
    VoiceCallCreate,
    VoiceCallCreated,
    VoiceCallStats,
    VoiceCallUpdate,
    VoiceCallUpdated,
)
from backend.app.db.session import get_db


class NoEchoRoute(APIRoute):
    """Route class that strips the echoed request input from 422 errors.

    FastAPI's default 422 body repeats the submitted input, which may contain a
    full phone number. We keep location, message and type only.
    """

    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError as exc:
                cleaned = [
                    {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
                    for e in exc.errors()
                ]
                raise RequestValidationError(cleaned)

        return handler


router = APIRouter(route_class=NoEchoRoute)


def require_service_token(x_service_token: Optional[str] = Header(default=None)) -> None:
    """Check X-Service-Token against env VOICE_SERVICE_TOKEN. 401 if missing or wrong."""
    expected = os.environ.get("VOICE_SERVICE_TOKEN", "")
    if not expected or not x_service_token or not hmac.compare_digest(
        x_service_token.encode(), expected.encode()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing service token."
        )


# --- Public ---

@router.get("/doctors", response_model=List[DoctorOut], tags=["Appointments"])
def get_doctors(
    speciality: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[DoctorOut]:
    """List active doctors, optionally by speciality."""
    return service.list_doctors(db, speciality)


@router.get("/slots", response_model=List[SlotOut], tags=["Appointments"])
def get_slots(
    doctor_id: Optional[int] = Query(default=None),
    speciality: Optional[str] = Query(default=None),
    date_: Optional[date] = Query(default=None, alias="date"),
    status_: Optional[Literal["open", "booked"]] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> List[SlotOut]:
    """List future slots (max 50), sorted by start time."""
    return service.list_slots(db, doctor_id, speciality, date_, status_)


@router.get("/appointments", response_model=List[AppointmentOut], tags=["Appointments"])
def get_appointments(
    status_: Optional[Literal["booked", "cancelled"]] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[AppointmentOut]:
    """List appointments, newest first. Phone is always masked."""
    return service.list_appointments(db, status_, limit)


@router.get("/voice/calls/stats", response_model=VoiceCallStats, tags=["Voice"])
def get_call_stats(db: Session = Depends(get_db)) -> VoiceCallStats:
    """Aggregate voice call statistics."""
    return service.call_stats(db)


# --- Service-only ---

@router.post(
    "/appointments",
    response_model=BookResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_service_token)],
    tags=["Appointments"],
)
def post_appointment(body: BookRequest, db: Session = Depends(get_db)) -> BookResponse:
    """Book a slot (service only)."""
    return service.book_appointment(db, body.slot_id, body.phone, body.patient_name, body.call_id)


@router.post(
    "/appointments/lookup",
    response_model=List[LookupItem],
    dependencies=[Depends(require_service_token)],
    tags=["Appointments"],
)
def post_lookup(body: PhoneRequest, db: Session = Depends(get_db)) -> List[LookupItem]:
    """Find active appointments for a phone (service only, phone in body)."""
    return service.lookup_active(db, body.phone)


@router.post(
    "/appointments/{appointment_id}/cancel",
    response_model=CancelResponse,
    dependencies=[Depends(require_service_token)],
    tags=["Appointments"],
)
def post_cancel(
    appointment_id: int, body: PhoneRequest, db: Session = Depends(get_db)
) -> CancelResponse:
    """Cancel an appointment (service only)."""
    return service.cancel_appointment(db, appointment_id, body.phone)


@router.post(
    "/voice/calls",
    response_model=VoiceCallCreated,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_service_token)],
    tags=["Voice"],
)
def post_call(body: VoiceCallCreate, db: Session = Depends(get_db)) -> VoiceCallCreated:
    """Start a call log row (service only)."""
    return VoiceCallCreated(id=service.create_call(db, body.id, body.started_at))


@router.patch(
    "/voice/calls/{call_id}",
    response_model=VoiceCallUpdated,
    dependencies=[Depends(require_service_token)],
    tags=["Voice"],
)
def patch_call(
    call_id: uuid.UUID, body: VoiceCallUpdate, db: Session = Depends(get_db)
) -> VoiceCallUpdated:
    """Finish a call log row (service only)."""
    call = service.update_call(db, call_id, body)
    return VoiceCallUpdated(id=call.id, outcome=call.outcome or "")
