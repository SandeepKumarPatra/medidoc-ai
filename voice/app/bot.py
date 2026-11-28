"""Builds and runs the Pipecat pipeline for one call (plan 8.1).

Pipeline (Pipecat 1.17):
  transport.input -> ElevenLabs realtime STT -> user aggregator (Silero VAD)
  -> Gemini LLM (tools) -> ElevenLabs TTS -> CallMonitor -> transport.output
  -> assistant aggregator.
PipelineWorker adds the RTVI processor and observer by itself; custom events
(call_state, booking_created, booking_cancelled, tool_started) go out with
rtvi.send_server_message().

CallController holds the call rules that do not need audio (idle prompt,
max length, call log). It is plain Python so tests can drive it directly.
Logs contain the call id only, never phone numbers or transcript text.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.backend_client import BackendClient
from app.config import Settings
from app.prompts import PROMPT_VERSION, build_system_prompt
from app.session import CallSession
from app.timefmt import today_with_weekday
from app.tools import VoiceTools, build_tool_schemas

logger = logging.getLogger("voice.bot")

GOODBYE_MAX = "We have reached the time limit for this call. Thank you for calling. Goodbye."
GOODBYE_IDLE = "I have not heard anything, so I will end the call now. Goodbye."
STILL_THERE = "Are you still there?"
GREETING_INSTRUCTION = (
    "The caller has just connected. Greet them in one short sentence as the "
    "MediDoc front desk and ask how you can help."
)


class CallController:
    """Idle, max-length and call-log rules for one call."""

    def __init__(
        self,
        session: CallSession,
        backend: BackendClient,
        settings: Settings,
        say: Callable[[str], Awaitable[None]],
        stop: Callable[[], Awaitable[None]],
        emit: Callable[[str, dict], Awaitable[None]],
        wait_bot_silent: Callable[[float], Awaitable[None]] | None = None,
    ):
        self.session = session
        self.backend = backend
        self.settings = settings
        self._say = say
        self._stop = stop
        self._emit = emit
        self._wait_bot_silent = wait_bot_silent
        self._idle_prompts = 0
        self._started = False
        self._ending = False
        self._finished = False
        self._max_task: asyncio.Task | None = None

    async def start(self) -> None:
        """Log the call start, tell the browser it is connected, start the timer."""
        if self._started:
            return
        self._started = True
        try:
            await self.backend.create_call(
                self.session.call_id,
                self.session.started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        except Exception:  # the call must work even if logging fails
            logger.warning("call log create failed call_id=%s", self.session.call_id)
        await self._emit("call_state", {"state": "connected"})
        self._max_task = asyncio.create_task(self._max_timer())

    async def _max_timer(self) -> None:
        await asyncio.sleep(self.settings.max_call_seconds)
        logger.info("max call length reached call_id=%s", self.session.call_id)
        await self.end_call(GOODBYE_MAX)

    def on_user_turn_started(self) -> None:
        """The caller spoke: reset the idle counter."""
        self._idle_prompts = 0

    def on_user_turn_stopped(self, had_speech: bool) -> None:
        """Count a caller speech turn. Empty turns (noise) are not counted."""
        if had_speech:
            self.session.turns += 1

    async def on_idle(self) -> None:
        """First silence: ask if the caller is there. Second silence: end the call."""
        if self._ending:
            return
        self._idle_prompts += 1
        if self._idle_prompts == 1:
            await self._say(STILL_THERE)
        else:
            logger.info("idle timeout call_id=%s", self.session.call_id)
            await self.end_call(GOODBYE_IDLE)

    async def end_call(self, goodbye: str | None = None) -> None:
        """Say goodbye, tell the browser the call ended, then stop the pipeline."""
        if self._ending:
            return
        self._ending = True
        if goodbye:
            await self._say(goodbye)
            if self._wait_bot_silent is not None:
                await self._wait_bot_silent(10.0)
        await self._emit("call_state", {"state": "ended"})
        await self._stop()

    async def finish(self) -> None:
        """Write the metadata-only call summary. Safe to call more than once."""
        if self._finished:
            return
        self._finished = True
        current = asyncio.current_task()
        if self._max_task is not None and self._max_task is not current:
            self._max_task.cancel()
        if not self._started:
            return  # the call never started, nothing to log
        try:
            await self.backend.finish_call(self.session.call_id, self.session.summary())
        except Exception:
            logger.warning("call log update failed call_id=%s", self.session.call_id)
        logger.info(
            "call finished call_id=%s outcome=%s turns=%d",
            self.session.call_id,
            self.session.final_outcome(),
            self.session.turns,
        )


async def run_bot(webrtc_connection, settings: Settings) -> None:
    """Run one call on a WebRTC connection until it ends."""
    # Pipecat imports are inside the function so that importing this module
    # (for CallController tests) stays cheap.
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.frames.frames import (
        BotStoppedSpeakingFrame,
        EndFrame,
        Frame,
        LLMRunFrame,
        MetricsFrame,
        TTSSpeakFrame,
    )
    from pipecat.metrics.metrics import TTFBMetricsData
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import (
        LLMContextAggregatorPair,
        LLMUserAggregatorParams,
    )
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    from pipecat.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
    from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
    from pipecat.services.google.llm import GoogleLLMService
    from pipecat.transcriptions.language import Language
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
    from pipecat.workers.runner import WorkerRunner

    session = CallSession()
    backend = BackendClient(settings.backend_url, settings.service_token)
    bot_silent = asyncio.Event()

    class CallMonitor(FrameProcessor):
        """Sits at the end of the pipeline: records TTFB metrics, sees bot silence."""

        async def process_frame(self, frame: Frame, direction: FrameDirection):
            await super().process_frame(frame, direction)
            if isinstance(frame, MetricsFrame):
                for item in frame.data:
                    if isinstance(item, TTFBMetricsData):
                        name = item.processor.lower()
                        if "llm" in name:
                            session.llm_ms.append(int(item.value * 1000))
                        elif "tts" in name:
                            session.tts_ms.append(int(item.value * 1000))
            elif isinstance(frame, BotStoppedSpeakingFrame):
                bot_silent.set()
            await self.push_frame(frame, direction)

    transport = SmallWebRTCTransport(
        webrtc_connection,
        TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    stt = ElevenLabsRealtimeSTTService(
        api_key=settings.elevenlabs_api_key,
        settings=ElevenLabsRealtimeSTTService.Settings(language=Language.EN),
    )
    tts = ElevenLabsTTSService(
        api_key=settings.elevenlabs_api_key,
        settings=ElevenLabsTTSService.Settings(voice=settings.elevenlabs_voice_id),
    )
    llm = GoogleLLMService(
        api_key=settings.gemini_api_key,
        settings=GoogleLLMService.Settings(
            model=settings.llm_model,
            system_instruction=build_system_prompt(today_with_weekday(tz_name=settings.timezone)),
            temperature=0.3,
        ),
    )

    worker: PipelineWorker | None = None

    async def emit(event: str, payload: dict) -> None:
        # RTVI "server-message"; the browser reads data.event and data.payload.
        await worker.rtvi.send_server_message({"event": event, "payload": payload})

    tools = VoiceTools(session, backend, emit=emit, timezone_name=settings.timezone)
    context = LLMContext(
        messages=[{"role": "user", "content": GREETING_INSTRUCTION}],
        tools=build_tool_schemas(tools),
    )
    user_agg, assistant_agg = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
            user_idle_timeout=settings.idle_seconds,
        ),
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_agg,
            llm,
            tts,
            CallMonitor(),
            transport.output(),
            assistant_agg,
        ]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True),
        idle_timeout_secs=None,  # idle handling is ours (CallController)
    )

    async def say(text: str) -> None:
        await worker.queue_frame(TTSSpeakFrame(text))

    async def stop() -> None:
        await worker.queue_frame(EndFrame())

    async def wait_bot_silent(timeout: float) -> None:
        bot_silent.clear()
        try:
            await asyncio.wait_for(bot_silent.wait(), timeout)
        except asyncio.TimeoutError:
            pass

    controller = CallController(session, backend, settings, say, stop, emit, wait_bot_silent)

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        await controller.start()
        await worker.queue_frame(LLMRunFrame())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client):
        logger.info("client disconnected call_id=%s", session.call_id)
        await worker.cancel()

    @user_agg.event_handler("on_user_turn_started")
    async def on_user_turn_started(_agg, _strategy):
        controller.on_user_turn_started()

    @user_agg.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(_agg, _strategy, message):
        controller.on_user_turn_stopped(bool(message.content and message.content.strip()))

    @user_agg.event_handler("on_user_turn_idle")
    async def on_user_turn_idle(_agg):
        await controller.on_idle()

    @worker.event_handler("on_pipeline_finished")
    async def on_pipeline_finished(_worker, _frame):
        await controller.finish()

    logger.info("call started call_id=%s prompt=%s", session.call_id, PROMPT_VERSION)
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await runner.run()
    except Exception:
        session.errored = True
        logger.exception("call crashed call_id=%s", session.call_id)
    finally:
        await controller.finish()
        await backend.aclose()
