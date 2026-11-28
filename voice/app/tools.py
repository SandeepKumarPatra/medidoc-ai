"""The 6 tools the LLM can call (contract Section 3).

VoiceTools holds the logic and is easy to test with a fake backend.
build_tool_schemas() wraps it as Pipecat FunctionSchema objects whose
handlers are registered automatically through LLMContext(tools=...).

Safety rule (plan D6): book_appointment and cancel_appointment refuse in
code, with no backend call, until the caller has confirmed the phone number.
Tool results are plain text for the LLM to speak from. Logs contain the call
id and tool names only, never phone numbers or text.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema

from app.backend_client import BackendClient, BackendHTTPError, BackendUnavailable
from app.phone import readback
from app.session import CallSession
from app.timefmt import spoken_datetime

logger = logging.getLogger("voice.tools")

TOOL_NAMES = (
    "set_caller_phone",
    "confirm_caller_phone",
    "check_doctor_availability",
    "book_appointment",
    "cancel_appointment",
    "ask_hospital_policy",
)

# Fixed texts from the contract.
BACKEND_DOWN = "The booking system is not reachable right now. Apologise and offer to try again."
MAX_SLOTS = 5

Emit = Callable[[str, dict], Awaitable[None]]


def _to_int(value: Any) -> int | None:
    """Gemini may send 57.0 or "57" for an integer argument."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _to_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


def _clean_name(name: str) -> str:
    """Lowercase, drop 'dr' and punctuation, for doctor name matching."""
    name = re.sub(r"\bdr\b\.?", " ", name.lower())
    return " ".join(re.sub(r"[^a-z ]", " ", name).split())


def _source_label(document: str, pages: str) -> str:
    """Turn ("visitor_policy.pdf", "p. 3") into "Visitor Policy, page 3"."""
    stem = re.sub(r"\.[A-Za-z0-9]+$", "", document or "")
    title = re.sub(r"[_\-]+", " ", stem).strip().title() or "Hospital policy"
    pages = (pages or "").strip()
    m = re.match(r"pp?\.\s*(\d+)(?:\s*-\s*(\d+))?", pages)
    if not m:
        return title
    if m.group(2):
        return f"{title}, pages {m.group(1)} to {m.group(2)}"
    return f"{title}, page {m.group(1)}"


class VoiceTools:
    """Tool logic for one call. All state lives in the CallSession."""

    def __init__(
        self,
        session: CallSession,
        backend: BackendClient,
        emit: Emit | None = None,
        timezone_name: str = "Asia/Kolkata",
    ):
        self.session = session
        self.backend = backend
        self._emit = emit
        self.tz = timezone_name

    # ---- helpers ------------------------------------------------------
    async def _start(self, name: str) -> None:
        """Count the tool and tell the browser, before any backend call."""
        self.session.record_tool(name)
        logger.info("tool=%s call_id=%s", name, self.session.call_id)
        await self.emit("tool_started", {"name": name})

    async def emit(self, event: str, payload: dict) -> None:
        """Send a browser event. Failures never break the tool."""
        if self._emit is None:
            return
        try:
            await self._emit(event, payload)
        except Exception:  # best effort, the call must go on
            logger.warning("emit failed event=%s call_id=%s", event, self.session.call_id)

    def _when(self, start_time: str) -> str:
        return spoken_datetime(start_time, self.tz)

    def _appt_text(self, a: dict) -> str:
        return f"id {a['id']}, {a['doctor_name']}, {a['speciality']}, {self._when(a['start_time'])}"

    # ---- 3.1 set_caller_phone -----------------------------------------
    async def set_caller_phone(self, phone: str = "") -> str:
        """Normalize the spoken number, store it as pending, return the read-back."""
        await self._start("set_caller_phone")
        normalized = self.session.set_pending(str(phone or ""))
        if normalized is None:
            return (
                "That number is not valid. It must be a 10 digit Indian mobile number. "
                "Ask the caller to say it again."
            )
        return (
            f"Number saved for confirmation. Read it back to the caller as: {readback(normalized)}. "
            "Then wait for a clear yes or no, and call confirm_caller_phone."
        )

    # ---- 3.2 confirm_caller_phone -------------------------------------
    async def confirm_caller_phone(self, confirmed: Any = False) -> str:
        """Apply the caller's yes or no to the pending number."""
        await self._start("confirm_caller_phone")
        flag = _to_bool(confirmed)
        if not self.session.confirm(flag):
            return "There is no number to confirm. Ask for the phone number first."
        if flag:
            return "Phone number confirmed."
        return "Number cleared. Ask the caller to say the number again."

    # ---- 3.3 check_doctor_availability --------------------------------
    async def check_doctor_availability(
        self,
        speciality: str | None = None,
        doctor_name: str | None = None,
        date: str | None = None,
    ) -> str:
        """List up to 5 open slots in short spoken form with slot ids."""
        await self._start("check_doctor_availability")
        if date:
            try:
                datetime.strptime(date, "%Y-%m-%d")
            except ValueError:
                return "That date is not valid. Ask the caller for the day again."
        try:
            doctor_id = None
            if doctor_name:
                doctors = await self.backend.list_doctors(speciality or None)
                wanted = _clean_name(doctor_name)
                match = next(
                    (
                        d
                        for d in doctors
                        if wanted and (wanted in _clean_name(d["name"]) or _clean_name(d["name"]) in wanted)
                    ),
                    None,
                )
                if match is None:
                    return (
                        "No doctor with that name. Ask the caller to choose a speciality instead."
                    )
                doctor_id = match["id"]
            slots = await self.backend.list_open_slots(
                speciality=speciality or None, date=date or None, doctor_id=doctor_id
            )
        except (BackendHTTPError, BackendUnavailable):
            return BACKEND_DOWN
        if not slots:
            return "No open slots found for that request. Offer another day or speciality."
        lines = [
            f"Slot {s['id']}: {s['doctor_name']}, {s['speciality']}, {self._when(s['start_time'])}."
            for s in slots[:MAX_SLOTS]
        ]
        return "\n".join(lines)

    # ---- 3.4 book_appointment -----------------------------------------
    async def book_appointment(self, slot_id: Any = None, patient_name: str | None = None) -> str:
        """Book a slot. Refuses in code if the phone is not confirmed."""
        await self._start("book_appointment")
        if not self.session.phone_confirmed:
            return "Cannot book yet. Confirm the phone number first."
        sid = _to_int(slot_id)
        if sid is None:
            return "That slot does not exist. Check availability again."
        try:
            appt = await self.backend.create_appointment(
                sid, self.session.confirmed_phone, patient_name or None, self.session.call_id
            )
        except BackendHTTPError as exc:
            if exc.status_code == 409:
                return "That slot was just taken. Say sorry and offer the next open slots."
            if exc.status_code == 404:
                return "That slot does not exist. Check availability again."
            if exc.status_code == 422:
                return "That slot cannot be booked. It may be in the past. Check availability again."
            return BACKEND_DOWN
        except BackendUnavailable:
            return BACKEND_DOWN
        self.session.outcome = "booked"
        await self.emit(
            "booking_created",
            {
                "appointment_id": appt["id"],
                "doctor_name": appt["doctor_name"],
                "speciality": appt["speciality"],
                "start_time": appt["start_time"],
            },
        )
        return (
            f"Booked. {appt['doctor_name']}, {appt['speciality']}, {self._when(appt['start_time'])}. "
            "Repeat the doctor, date and time to the caller."
        )

    # ---- 3.5 cancel_appointment ---------------------------------------
    async def cancel_appointment(self, appointment_id: Any = None) -> str:
        """Find or cancel an appointment. Refuses in code if the phone is not confirmed."""
        await self._start("cancel_appointment")
        if not self.session.phone_confirmed:
            return "Cannot cancel yet. Confirm the phone number first."
        phone = self.session.confirmed_phone
        aid = _to_int(appointment_id)
        if aid is None:
            try:
                found = await self.backend.lookup_appointments(phone)
            except (BackendHTTPError, BackendUnavailable):
                return BACKEND_DOWN
            if not found:
                return "No active appointments found for this number."
            if len(found) == 1:
                a = found[0]
                return (
                    f"One appointment found: {self._appt_text(a)}. "
                    f"Ask the caller: Shall I cancel this? After a clear yes, call "
                    f"cancel_appointment again with appointment_id {a['id']}."
                )
            listed = "; ".join(self._appt_text(a) for a in found)
            return f"Several appointments found: {listed}. Ask which one to cancel."
        try:
            await self.backend.cancel_appointment(aid, phone)
        except BackendHTTPError as exc:
            if exc.status_code == 403:
                return "That appointment does not belong to this number."
            if exc.status_code == 404:
                return "Appointment not found."
            if exc.status_code == 409:
                return "That appointment is already cancelled."
            return BACKEND_DOWN
        except BackendUnavailable:
            return BACKEND_DOWN
        self.session.outcome = "cancelled"
        await self.emit("booking_cancelled", {"appointment_id": aid})
        return "Appointment cancelled."

    # ---- 3.6 ask_hospital_policy --------------------------------------
    async def ask_hospital_policy(self, question: str = "") -> str:
        """Ask the MediDoc RAG (parent_child, top_k 3) and return answer plus source."""
        await self._start("ask_hospital_policy")
        try:
            data = await self.backend.ask(str(question or ""))
        except (BackendHTTPError, BackendUnavailable):
            return BACKEND_DOWN
        answer = re.sub(r"\s*\[[^\]]*\]", "", data.get("answer") or "").strip()
        sources = data.get("citations") or data.get("sources") or []
        if not answer or "not found in the provided" in answer.lower() or not sources:
            return (
                "The policy documents do not contain this information. "
                "Tell the caller you do not have it."
            )
        labels: list[str] = []
        for s in sources:
            label = _source_label(s.get("document", ""), s.get("pages", ""))
            if label not in labels:
                labels.append(label)
            if len(labels) == 2:
                break
        return f"Answer: {answer} Source: {'; '.join(labels)}."


# ---- Pipecat schemas ----------------------------------------------------

TOOL_SPECS: list[tuple[str, str, dict, list[str]]] = [
    (
        "set_caller_phone",
        "Save the phone number the caller said. Returns the text to read back to the caller.",
        {"phone": {"type": "string", "description": "The phone number exactly as heard, digits only."}},
        ["phone"],
    ),
    (
        "confirm_caller_phone",
        "Call after the caller says yes or no to the read-back of their phone number.",
        {"confirmed": {"type": "boolean", "description": "true if the caller said yes, false if no."}},
        ["confirmed"],
    ),
    (
        "check_doctor_availability",
        "List open appointment slots. Does not need a phone number.",
        {
            "speciality": {
                "type": "string",
                "description": "One of: General Medicine, Cardiology, Pediatrics, Orthopedics, Dermatology, ENT.",
            },
            "doctor_name": {"type": "string", "description": "Doctor name, if the caller asked for one."},
            "date": {"type": "string", "description": "Day as YYYY-MM-DD."},
        },
        [],
    ),
    (
        "book_appointment",
        "Book a slot by its id. Only after the phone number is confirmed.",
        {
            "slot_id": {"type": "integer", "description": "The slot id from check_doctor_availability."},
            "patient_name": {"type": "string", "description": "Caller name, optional."},
        },
        ["slot_id"],
    ),
    (
        "cancel_appointment",
        "Find the caller's appointments (no id) or cancel one (with id). Only after the phone number is confirmed.",
        {"appointment_id": {"type": "integer", "description": "Id of the appointment to cancel, after the caller said yes."}},
        [],
    ),
    (
        "ask_hospital_policy",
        "Answer a hospital policy question from the hospital documents. Says the source name.",
        {"question": {"type": "string", "description": "The caller's policy question."}},
        ["question"],
    ),
]


def build_tool_schemas(tools: VoiceTools) -> ToolsSchema:
    """Return the 6 tools as a Pipecat ToolsSchema with handlers attached.

    Passing this to LLMContext(tools=...) registers the handlers automatically.
    """

    def make_handler(name: str):
        method = getattr(tools, name)

        async def handler(params) -> None:  # params: FunctionCallParams
            try:
                text = await method(**dict(params.arguments))
            except TypeError:
                text = "The request was not understood. Ask the caller again."
            except Exception:  # unhandled failure: outcome becomes "error"
                logger.exception("tool=%s failed call_id=%s", name, tools.session.call_id)
                tools.session.errored = True
                text = BACKEND_DOWN
            await params.result_callback(text)

        return handler

    schemas = [
        FunctionSchema(
            name=name,
            description=description,
            properties=props,
            required=required,
            handler=make_handler(name),
        )
        for name, description, props, required in TOOL_SPECS
    ]
    return ToolsSchema(standard_tools=schemas)
