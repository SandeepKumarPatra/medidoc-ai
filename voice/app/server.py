"""FastAPI entry point of the voice service (port 7860).

POST  /api/offer  WebRTC offer from the browser (Pipecat SmallWebRTC format),
                  returns the SDP answer and starts a call in the background.
PATCH /api/offer  trickle ICE candidates for an existing peer connection.
GET   /health     liveness check, also says which env vars are missing.

Run on the host:  python -m app.server   (from the voice/ folder)
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# These request types must be imported at module level: FastAPI reads them
# from the route annotations (postponed annotations cannot see local imports).
from pipecat.transports.smallwebrtc.request_handler import (
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from app.bot import run_bot
from app.config import Settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# httpx logs request URLs; none contain phone numbers, but keep logs quiet anyway.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("voice.server")


def create_app(settings: Settings | None = None, bot_runner=run_bot) -> FastAPI:
    """Build the app. bot_runner can be replaced in tests (no real call)."""
    settings = settings or Settings.from_env()
    handler_box: list = []

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        for h in handler_box:  # close open peer connections on shutdown
            await h.close()

    app = FastAPI(title="MediDoc Voice Desk", version="1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    tasks: set[asyncio.Task] = set()  # keep references so calls are not garbage collected

    handler = SmallWebRTCRequestHandler()
    handler_box.append(handler)

    @app.get("/health")
    async def health() -> dict:
        """Liveness plus a list of missing env var NAMES (never values)."""
        missing = settings.missing_for_call()
        return {"status": "ok" if not missing else "degraded", "missing_env": missing}

    @app.post("/api/offer")
    async def offer(request: SmallWebRTCRequest) -> dict | None:
        """Accept a WebRTC offer and start the bot for this connection."""
        missing = settings.missing_for_call()
        if missing:
            raise HTTPException(status_code=503, detail=f"Missing env vars: {', '.join(missing)}")

        async def on_connection(connection) -> None:
            task = asyncio.create_task(bot_runner(connection, settings))
            tasks.add(task)
            task.add_done_callback(tasks.discard)

        return await handler.handle_web_request(request, on_connection)

    @app.patch("/api/offer")
    async def ice_candidate(request: SmallWebRTCPatchRequest) -> dict:
        """Add trickled ICE candidates."""
        await handler.handle_patch_request(request)
        return {"status": "success"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.server:app", host="0.0.0.0", port=Settings.from_env().port)
