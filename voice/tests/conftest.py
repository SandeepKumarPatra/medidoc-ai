"""Shared test helpers: a BackendClient wired to respx, and an event recorder."""

import pytest
import respx

from app.backend_client import BackendClient
from app.session import CallSession
from app.tools import VoiceTools

BASE = "http://backend.test"


class Events:
    """Collects browser events sent by the tools."""

    def __init__(self):
        self.items: list[tuple[str, dict]] = []

    async def __call__(self, event: str, payload: dict) -> None:
        self.items.append((event, payload))

    @property
    def names(self) -> list[str]:
        return [n for n, _ in self.items]


@pytest.fixture
def api():
    """respx router that catches every backend call (no real network)."""
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        yield router


@pytest.fixture
async def backend(api):
    client = BackendClient(BASE, "tok")
    yield client
    await client.aclose()


@pytest.fixture
def events():
    return Events()


@pytest.fixture
def session():
    return CallSession()


@pytest.fixture
def tools(session, backend, events):
    return VoiceTools(session, backend, emit=events)


@pytest.fixture
def confirmed(session):
    """A session whose phone was confirmed."""
    session.set_pending("9848012345")
    session.confirm(True)
    return session
