"""SQLAlchemy models for doctors, slots, appointments and voice call metadata."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.models import Base


class Doctor(Base):
    """Synthetic doctor."""

    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    speciality: Mapped[str] = mapped_column(Text, nullable=False)
    room: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


class Slot(Base):
    """A 30 minute bookable slot ('open' or 'booked')."""

    __tablename__ = "slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")

    doctor: Mapped[Doctor] = relationship("Doctor")

    __table_args__ = (
        UniqueConstraint("doctor_id", "start_time", name="uq_slots_doctor_start"),
        Index("ix_slots_start_time", "start_time"),
        Index("ix_slots_doctor_status", "doctor_id", "status"),
    )


class Appointment(Base):
    """Appointment on a slot. Phone is stored normalized (10 digits)."""

    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("slots.id"), nullable=False)
    patient_phone: Mapped[str] = mapped_column(Text, nullable=False)
    patient_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="booked")
    call_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    slot: Mapped[Slot] = relationship("Slot")

    __table_args__ = (
        # No double booking: only one 'booked' appointment per slot.
        Index(
            "uq_appointments_slot_booked",
            "slot_id",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
        Index("ix_appointments_phone_status", "patient_phone", "status"),
    )


class VoiceCall(Base):
    """Voice call metadata only. Never text, transcripts or phone numbers."""

    __tablename__ = "voice_calls"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    turns: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tools_used: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    outcome: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    avg_llm_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_tts_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
