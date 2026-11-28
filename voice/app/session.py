"""Per-call state (plan 8.2). One CallSession per phone call.

Holds only metadata: phone state, tool counters and timing. It never holds
transcript text. The phone fields are in memory only and never logged.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.phone import normalize_phone


@dataclass
class CallSession:
    """State for one call: phone confirmation, tool usage, turns, outcome."""

    call_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    pending_phone: str | None = None
    confirmed_phone: str | None = None
    tools_used: dict[str, int] = field(default_factory=dict)
    turns: int = 0  # caller speech turns
    outcome: str | None = None  # latest successful action: "booked" or "cancelled"
    errored: bool = False  # set on an unhandled failure
    llm_ms: list[int] = field(default_factory=list)
    tts_ms: list[int] = field(default_factory=list)

    def record_tool(self, name: str) -> None:
        """Count one use of a tool."""
        self.tools_used[name] = self.tools_used.get(name, 0) + 1

    def set_pending(self, raw: str) -> str | None:
        """Normalize and store a pending phone. Returns it, or None if invalid.

        On invalid input pending_phone is left unchanged.
        """
        phone = normalize_phone(raw)
        if phone is not None:
            self.pending_phone = phone
        return phone

    def confirm(self, confirmed: bool) -> bool:
        """Apply the caller's yes/no. Returns False if there was nothing to confirm."""
        if not self.pending_phone:
            return False
        if confirmed:
            self.confirmed_phone = self.pending_phone
        else:
            self.pending_phone = None
            self.confirmed_phone = None
        return True

    @property
    def phone_confirmed(self) -> bool:
        """True once the caller said yes to the read-back."""
        return bool(self.confirmed_phone)

    def final_outcome(self) -> str:
        """Outcome rule from the contract.

        error: unhandled failure. booked/cancelled: latest successful action.
        abandoned: zero caller speech turns. info_only: caller spoke, no
        booking or cancel succeeded.
        """
        if self.errored:
            return "error"
        if self.outcome in ("booked", "cancelled"):
            return self.outcome
        if self.turns == 0:
            return "abandoned"
        return "info_only"

    def duration_ms(self, now: datetime | None = None) -> int:
        """Call length so far in milliseconds."""
        end = now or datetime.now(timezone.utc)
        return max(0, int((end - self.started_at).total_seconds() * 1000))

    def summary(self, now: datetime | None = None) -> dict:
        """Body for PATCH /voice/calls/{id}. Metadata only."""
        end = now or datetime.now(timezone.utc)
        body: dict = {
            "ended_at": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "duration_ms": self.duration_ms(end),
            "turns": self.turns,
            "tools_used": dict(self.tools_used),
            "outcome": self.final_outcome(),
        }
        if self.llm_ms:
            body["avg_llm_ms"] = int(sum(self.llm_ms) / len(self.llm_ms))
        if self.tts_ms:
            body["avg_tts_ms"] = int(sum(self.tts_ms) / len(self.tts_ms))
        return body
