"""Server routes without a real call."""

import dataclasses

from fastapi.testclient import TestClient

from app.config import Settings
from app.server import create_app

BASE = Settings(
    elevenlabs_api_key="", elevenlabs_voice_id="", gemini_api_key="", llm_model="m",
    service_token="t", backend_url="http://backend.test", max_call_seconds=300,
    timezone="Asia/Kolkata", port=7860, cors_origins=("http://localhost:5173",), idle_seconds=20,
)


def test_health_lists_missing_env_names_only():
    client = TestClient(create_app(BASE))
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert set(body["missing_env"]) == {"ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "GEMINI_API_KEY"}


def test_health_ok_when_configured():
    s = dataclasses.replace(BASE, elevenlabs_api_key="k", elevenlabs_voice_id="v", gemini_api_key="g")
    body = TestClient(create_app(s)).get("/health").json()
    assert body == {"status": "ok", "missing_env": []}


def test_offer_refused_when_keys_missing():
    resp = TestClient(create_app(BASE)).post("/api/offer", json={"sdp": "x", "type": "offer"})
    assert resp.status_code == 503
    assert "ELEVENLABS_API_KEY" in resp.json()["detail"]


def test_cors_allows_frontend_origin():
    client = TestClient(create_app(BASE))
    resp = client.options(
        "/api/offer",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
