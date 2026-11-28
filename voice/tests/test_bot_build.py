"""Builds the real Pipecat pipeline with dummy keys and a fake connection.

No network, no audio: WorkerRunner.run is replaced so nothing starts. This
checks that every class name, setting and event handler name still matches
the pinned Pipecat version.
"""

from unittest.mock import AsyncMock, MagicMock, patch

from app.bot import run_bot
from app.config import Settings


def _settings() -> Settings:
    return Settings(
        elevenlabs_api_key="x", elevenlabs_voice_id="voice", gemini_api_key="x",
        llm_model="gemini-2.5-flash", service_token="t", backend_url="http://backend.test",
        max_call_seconds=300, timezone="Asia/Kolkata", port=7860, cors_origins=(), idle_seconds=20,
    )


async def test_pipeline_builds_without_network():
    fake_connection = MagicMock()
    with patch("pipecat.workers.runner.WorkerRunner.run", new=AsyncMock()), patch(
        "pipecat.workers.runner.WorkerRunner.add_workers", new=AsyncMock()
    ) as add_workers:
        await run_bot(fake_connection, _settings())
    worker = add_workers.call_args.args[0]
    assert worker.rtvi is not None
