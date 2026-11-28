"""Pydantic request and response models for the appointments API."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Dict, Literal, Optional

from pydantic import BaseModel, Field, PlainSerializer


def _fmt_utc(value: datetime) -> str:
    """Format a datetime as an ISO 8601 UTC string, e.g. 2026-12-02T05:00:00Z."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


UtcDatetime = Annotated[datetime, PlainSerializer(_fmt_utc, return_type=str)]

Outcome = Literal["booked", "cancelled", "info_only", "abandoned", "error"]


class DoctorOut(BaseModel):
    """Active doctor."""

    id: int
    name: str
    speciality: str
    room: str


class SlotOut(BaseModel):
    """Slot with doctor info."""

    id: int
    doctor_id: int
    doctor_name: str
    speciality: str
    start_time: UtcDatetime
    end_time: UtcDatetime
    status: str


class AppointmentOut(BaseModel):
    """Dashboard appointment row (phone masked)."""

    id: int
    doctor_name: str
    speciality: str
    start_time: UtcDatetime
    status: str
    phone_masked: str
    created_at: UtcDatetime
    cancelled_at: Optional[UtcDatetime] = None


class LookupItem(BaseModel):
    """Active appointment returned by lookup (phone masked)."""

    id: int
    doctor_name: str
    speciality: str
    start_time: UtcDatetime
    status: str
    phone_masked: str


class BookRequest(BaseModel):
    """POST /appointments body."""

    slot_id: int
    phone: str
    patient_name: Optional[str] = None
    call_id: Optional[uuid.UUID] = None


class BookResponse(BaseModel):
    """POST /appointments 201 body."""

    id: int
    doctor_name: str
    speciality: str
    start_time: UtcDatetime
    phone_masked: str


class PhoneRequest(BaseModel):
    """Body carrying only a phone (lookup and cancel)."""

    phone: str


class CancelResponse(BaseModel):
    """POST /appointments/{id}/cancel 200 body."""

    id: int
    status: str
    cancelled_at: UtcDatetime


class VoiceCallCreate(BaseModel):
    """POST /voice/calls body."""

    id: uuid.UUID
    started_at: datetime


class VoiceCallCreated(BaseModel):
    """POST /voice/calls 201 body."""

    id: uuid.UUID


class VoiceCallUpdate(BaseModel):
    """PATCH /voice/calls/{id} body."""

    ended_at: datetime
    duration_ms: int = Field(ge=0)
    turns: int = Field(ge=0)
    tools_used: Dict[str, int]
    outcome: Outcome
    avg_llm_ms: Optional[int] = Field(default=None, ge=0)
    avg_tts_ms: Optional[int] = Field(default=None, ge=0)


class VoiceCallUpdated(BaseModel):
    """PATCH /voice/calls/{id} 200 body."""

    id: uuid.UUID
    outcome: str


class VoiceCallStats(BaseModel):
    """GET /voice/calls/stats body."""

    total_calls: int = 0
    bookings: int = 0
    cancellations: int = 0
    avg_duration_ms: int = 0
    outcomes: Dict[str, int] = Field(default_factory=dict)
