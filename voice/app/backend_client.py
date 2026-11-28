"""httpx client for the MediDoc backend (contract Section 2).

Rules: every request carries X-Service-Token. A phone number is only ever
sent inside a JSON body (never in a URL). Errors are raised as
BackendHTTPError (non-2xx) or BackendUnavailable (network problem), so the
tools can map them to the fixed texts in the contract.
"""

from __future__ import annotations

from typing import Any

import httpx


class BackendHTTPError(Exception):
    """The backend answered with a non-2xx status."""

    def __init__(self, status_code: int):
        super().__init__(f"backend returned {status_code}")
        self.status_code = status_code


class BackendUnavailable(Exception):
    """The backend could not be reached (connection error or timeout)."""


class BackendClient:
    """Small async wrapper around the backend REST API."""

    def __init__(
        self,
        base_url: str,
        service_token: str,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-Service-Token": service_token},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        """Close the underlying connection pool."""
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise BackendUnavailable(type(exc).__name__) from None
        if resp.status_code >= 400:
            raise BackendHTTPError(resp.status_code)
        try:
            return resp.json()
        except ValueError:
            raise BackendHTTPError(resp.status_code) from None

    # ---- public reads -------------------------------------------------
    async def list_doctors(self, speciality: str | None = None) -> list[dict]:
        """GET /doctors."""
        params = {"speciality": speciality} if speciality else None
        return await self._request("GET", "/doctors", params=params)

    async def list_open_slots(
        self,
        speciality: str | None = None,
        date: str | None = None,
        doctor_id: int | None = None,
    ) -> list[dict]:
        """GET /slots with status=open."""
        params: dict[str, Any] = {"status": "open"}
        if speciality:
            params["speciality"] = speciality
        if date:
            params["date"] = date
        if doctor_id is not None:
            params["doctor_id"] = doctor_id
        return await self._request("GET", "/slots", params=params)

    async def ask(self, question: str) -> dict:
        """POST /ask with the voice settings (parent_child, top_k 3)."""
        body = {"question": question, "mode": "parent_child", "top_k": 3}
        return await self._request("POST", "/ask", json=body)

    # ---- service-only writes (phone only in JSON body) ----------------
    async def create_appointment(
        self, slot_id: int, phone: str, patient_name: str | None, call_id: str | None
    ) -> dict:
        """POST /appointments."""
        body: dict[str, Any] = {"slot_id": slot_id, "phone": phone}
        if patient_name:
            body["patient_name"] = patient_name
        if call_id:
            body["call_id"] = call_id
        return await self._request("POST", "/appointments", json=body)

    async def lookup_appointments(self, phone: str) -> list[dict]:
        """POST /appointments/lookup."""
        return await self._request("POST", "/appointments/lookup", json={"phone": phone})

    async def cancel_appointment(self, appointment_id: int, phone: str) -> dict:
        """POST /appointments/{id}/cancel."""
        return await self._request(
            "POST", f"/appointments/{int(appointment_id)}/cancel", json={"phone": phone}
        )

    # ---- call log (metadata only) ------------------------------------
    async def create_call(self, call_id: str, started_at: str) -> dict:
        """POST /voice/calls."""
        return await self._request(
            "POST", "/voice/calls", json={"id": call_id, "started_at": started_at}
        )

    async def finish_call(self, call_id: str, summary: dict) -> dict:
        """PATCH /voice/calls/{id}."""
        return await self._request("PATCH", f"/voice/calls/{call_id}", json=summary)
