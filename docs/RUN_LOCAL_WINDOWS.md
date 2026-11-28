# Running MediDoc AI Locally on Windows (Phase 9 Integration)

On Windows, **Postgres** and **Backend** run in Docker, while the **Voice service** runs directly on the host (`voice\.venv`) on port `7860` because WebRTC UDP/ICE networking inside Docker Desktop on Windows is unreliable. The **Frontend** runs via Vite on port `5173`.

## Prerequisites

- Docker Desktop running
- Root `.env` configured with `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `VOICE_LLM_MODEL`, `VOICE_SERVICE_TOKEN`, `BACKEND_URL=http://localhost:8000`, `VOICE_MAX_CALL_SECONDS=300`, `CLINIC_TIMEZONE=Asia/Kolkata`, and `GEMINI_API_KEY`
- `voice\.venv` created with `voice/requirements.txt` (`pipecat-ai==1.17.0`)
- `frontend\node_modules` installed (`npm install` in `frontend\`)

Open **3 PowerShell terminals** at the repository root.

---

## Terminal 1: Postgres + Backend (Docker)

```powershell
docker compose up -d --build postgres backend
```

Wait for the backend to finish starting (the backend automatically seeds synthetic doctors and future slots on startup), then verify:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Expected response: `status: ok`, `database: connected`.

---

## Terminal 2: Voice Service (Host, port 7860)

```powershell
cd voice
.\.venv\Scripts\Activate.ps1
python -m app.server
```

Once `Uvicorn running on http://0.0.0.0:7860` appears, verify from another PowerShell prompt:

```powershell
Invoke-RestMethod http://localhost:7860/health
```

Expected response: `status: ok`, `missing_env: @()`.

---

## Terminal 3: Frontend (Vite, port 5173)

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` in Chrome or Edge, open **Voice Desk** in the sidebar, and click **Try Call** (allow microphone access when prompted).
