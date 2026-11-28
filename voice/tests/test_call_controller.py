"""CallController: idle prompt/end, max length, call log. No audio."""

import asyncio
import dataclasses
import json

import httpx

from app.bot import GOODBYE_IDLE, GOODBYE_MAX, STILL_THERE, CallController
from app.config import Settings
from app.session import CallSession

SETTINGS = Settings(
    elevenlabs_api_key="", elevenlabs_voice_id="", gemini_api_key="", llm_model="m",
    service_token="t", backend_url="http://backend.test", max_call_seconds=300,
    timezone="Asia/Kolkata", port=7860, cors_origins=(), idle_seconds=20,
)


def make(backend, events, settings=SETTINGS):
    said, stopped = [], []

    async def say(text):
        said.append(text)

    async def stop():
        stopped.append(True)

    session = CallSession()
    ctl = CallController(session, backend, settings, say, stop, events)
    return ctl, session, said, stopped


async def test_start_logs_call_and_emits_connected(api, backend, events):
    route = api.post("/voice/calls").mock(return_value=httpx.Response(201, json={}))
    ctl, session, _, _ = make(backend, events)
    await ctl.start()
    await ctl.start()  # idempotent
    assert route.call_count == 1
    assert json.loads(route.calls.last.request.content)["id"] == session.call_id
    assert events.items == [("call_state", {"state": "connected"})]
    await ctl.finish()


async def test_first_idle_prompts_second_idle_ends(api, backend, events):
    ctl, _, said, stopped = make(backend, events)
    await ctl.on_idle()
    assert said == [STILL_THERE] and not stopped
    await ctl.on_idle()
    assert said == [STILL_THERE, GOODBYE_IDLE]
    assert stopped == [True]
    assert ("call_state", {"state": "ended"}) in events.items


async def test_caller_speech_resets_idle_counter(api, backend, events):
    ctl, _, said, stopped = make(backend, events)
    await ctl.on_idle()
    ctl.on_user_turn_started()
    await ctl.on_idle()
    assert said == [STILL_THERE, STILL_THERE] and not stopped


async def test_idle_after_end_is_ignored(api, backend, events):
    ctl, _, said, _ = make(backend, events)
    await ctl.end_call("bye")
    await ctl.on_idle()
    assert said == ["bye"]


async def test_max_call_length_ends_call(api, backend, events):
    api.post("/voice/calls").mock(return_value=httpx.Response(201, json={}))
    ctl, _, said, stopped = make(backend, events, dataclasses.replace(SETTINGS, max_call_seconds=0))
    await ctl.start()
    await asyncio.sleep(0.05)
    assert said == [GOODBYE_MAX]
    assert stopped == [True]
    assert ("call_state", {"state": "ended"}) in events.items
    await ctl.finish()


async def test_end_call_only_once(api, backend, events):
    ctl, _, _, stopped = make(backend, events)
    await ctl.end_call()
    await ctl.end_call()
    assert stopped == [True]
    assert events.names.count("call_state") == 1


async def test_empty_turns_are_not_counted(api, backend, events):
    ctl, session, _, _ = make(backend, events)
    ctl.on_user_turn_stopped(False)
    assert session.turns == 0
    ctl.on_user_turn_stopped(True)
    assert session.turns == 1


async def test_finish_patches_metadata_with_outcome(api, backend, events):
    api.post("/voice/calls").mock(return_value=httpx.Response(201, json={}))
    patch = api.patch(url__regex=r"/voice/calls/.+").mock(return_value=httpx.Response(200, json={}))
    ctl, session, _, _ = make(backend, events)
    await ctl.start()
    session.turns = 3
    session.record_tool("book_appointment")
    session.outcome = "booked"
    session.set_pending("9848012345")
    await ctl.finish()
    await ctl.finish()  # only one PATCH
    assert patch.call_count == 1
    body = json.loads(patch.calls.last.request.content)
    assert body["outcome"] == "booked" and body["turns"] == 3
    assert body["tools_used"] == {"book_appointment": 1}
    assert "9848012345" not in patch.calls.last.request.content.decode()


async def test_finish_outcome_abandoned_without_speech(api, backend, events):
    api.post("/voice/calls").mock(return_value=httpx.Response(201, json={}))
    patch = api.patch(url__regex=r"/voice/calls/.+").mock(return_value=httpx.Response(200, json={}))
    ctl, _, _, _ = make(backend, events)
    await ctl.start()
    await ctl.finish()
    assert json.loads(patch.calls.last.request.content)["outcome"] == "abandoned"


async def test_call_log_failure_does_not_break_call(api, backend, events):
    api.post("/voice/calls").mock(side_effect=httpx.ConnectError("down"))
    api.patch(url__regex=r"/voice/calls/.+").mock(side_effect=httpx.ConnectError("down"))
    ctl, _, _, _ = make(backend, events)
    await ctl.start()
    await ctl.finish()
    assert ("call_state", {"state": "connected"}) in events.items


async def test_finish_without_start_logs_nothing(api, backend, events):
    ctl, _, _, _ = make(backend, events)
    await ctl.finish()
    assert len(api.calls) == 0
