# Phase 9 Contract: Voice Front Desk

Source: `docs/PHASE9_PLAN.txt` Sections 6, 7 and 8.5 (tools from 8.3).
Backend, voice and frontend agents must follow this file exactly.
Do not change it without asking the owner.

Items marked **[added]** are not spelled out in the plan. They are the
smallest shape needed to make the contract complete. Confirm them when you
read this file.

---

## 0. Conventions

- Times are stored in UTC. API responses use ISO 8601 UTC strings
  (`2026-12-02T05:00:00Z`). The UI and the voice agent show them in
  `Asia/Kolkata`.
- Phone numbers: stored as 10 digits, for example `9848012345`.
  Dashboard responses only ever contain `phone_masked`, for example
  `******2345`. The full phone is accepted only by service-only write
  endpoints.
- Full phone numbers never appear in any URL (path or query string),
  because uvicorn access logs record URLs. A phone is only ever sent in a
  JSON request body.
- Service-only endpoints need header `X-Service-Token: <VOICE_SERVICE_TOKEN>`.
  Missing or wrong token gives `401`.
- Error body for every non-2xx response (FastAPI default):
  `{"detail": "<message>"}`. For `422` validation errors FastAPI's own
  `detail` list is allowed.
- Never log or return transcript text or full phone numbers.

### Phone normalization (rule used by backend `phone.py` and voice `phone.py`)

1. Keep digits only.
2. Strip a leading `91` when 12 digits long (from `+91`), or a leading `0`
   when 11 digits long.
3. Result must be exactly 10 digits and start with 6, 7, 8 or 9.
4. Otherwise invalid: backend returns `422`, voice tool returns error text.

Examples: `+91 98480 12345` -> `9848012345`, `098480-12345` -> `9848012345`,
`9848012345` -> `9848012345`. Invalid: `12345`, `5848012345`.

Read-back format: two groups of five digits, `98480 12345`.

---

## 1. Database tables

All tables live in the existing MediDoc Postgres database.

### doctors

| Column | Type | Notes |
|---|---|---|
| id | integer PK | |
| name | text, not null | synthetic names only |
| speciality | text, not null | |
| room | text, not null | |
| active | boolean, not null | default `true` |

### slots

| Column | Type | Notes |
|---|---|---|
| id | integer PK | |
| doctor_id | integer FK -> doctors.id, not null | |
| start_time | timestamptz, not null | UTC |
| end_time | timestamptz, not null | UTC |
| status | text, not null | `'open'` or `'booked'` |

Constraints and indexes:
- `UNIQUE (doctor_id, start_time)`
- `INDEX (start_time)`
- `INDEX (doctor_id, status)`

### appointments

| Column | Type | Notes |
|---|---|---|
| id | integer PK | |
| slot_id | integer FK -> slots.id, not null | |
| patient_phone | text, not null | normalized, 10 digits |
| patient_name | text, nullable | |
| status | text, not null | `'booked'` or `'cancelled'` |
| call_id | uuid, nullable | voice_calls.id of the call that made it |
| created_at | timestamptz, not null | |
| cancelled_at | timestamptz, nullable | |

Constraints and indexes:
- `UNIQUE INDEX ON appointments (slot_id) WHERE status = 'booked'`
  (no double booking)
- `INDEX (patient_phone, status)`
- Booking must also take `SELECT ... FOR UPDATE` on the slot row.

### voice_calls (metadata only, NEVER text)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| started_at | timestamptz, not null | |
| ended_at | timestamptz, nullable | |
| duration_ms | integer, nullable | |
| turns | integer, nullable | |
| tools_used | JSONB, nullable | tool name -> count, e.g. `{"check_doctor_availability": 2, "book_appointment": 1}` |
| outcome | text, nullable | `'booked'`, `'cancelled'`, `'info_only'`, `'abandoned'`, `'error'` |
| avg_llm_ms | integer, nullable | |
| avg_tts_ms | integer, nullable | |

### Seed data (synthetic, idempotent)

- 6 doctors: General Medicine, Cardiology, Pediatrics, Orthopedics,
  Dermatology, ENT. Synthetic names only.
- Slots for the next 7 days, Monday to Saturday, 09:00-13:00 and
  14:00-17:00 Asia/Kolkata, 30 minutes each. About 30% pre-booked.
- The seed only inserts missing future slots, using
  `INSERT ... ON CONFLICT (doctor_id, start_time) DO NOTHING`. Running it
  twice must not duplicate anything.
- The seed must never delete or change a slot that has an appointment
  (booked or cancelled), and never touches existing appointments.

### Audit log

Every appointment write (book, cancel) adds a row to the existing
`audit_log` table. Metadata only. `pii_items_masked` counts the phone.
No raw phone, no text.

---

## 2. Backend REST endpoints

Base URL: `BACKEND_URL` (default `http://localhost:8000`).

### 2.1 Public endpoints (dashboard and voice)

#### GET /doctors

Query: `speciality` (optional, case-insensitive match). Returns active
doctors only.

`200`
```json
[
  {"id": 1, "name": "Dr. Asha Rao", "speciality": "General Medicine", "room": "101"},
  {"id": 2, "name": "Dr. Vikram Nair", "speciality": "Cardiology", "room": "204"}
]
```

#### GET /slots

Query (all optional): `doctor_id`, `speciality`, `date` (`YYYY-MM-DD`,
interpreted in Asia/Kolkata), `status` (`open` or `booked`).
Sorted by `start_time`, at most 50 rows.
By default only slots with `start_time` later than now are returned,
whatever the other filters are. Past slots are never returned.

`200`
```json
[
  {
    "id": 57,
    "doctor_id": 2,
    "doctor_name": "Dr. Vikram Nair",
    "speciality": "Cardiology",
    "start_time": "2026-12-02T05:00:00Z",
    "end_time": "2026-12-02T05:30:00Z",
    "status": "open"
  }
]
```

`422` on bad `date` format or bad `status` **[added]**.

#### GET /appointments

Query (optional): `status` (`booked` or `cancelled`), `limit`
(default 50, max 200 **[added]**). Newest first **[added]**.
Never returns a full phone.

`200`
```json
[
  {
    "id": 12,
    "doctor_name": "Dr. Vikram Nair",
    "speciality": "Cardiology",
    "start_time": "2026-12-02T05:00:00Z",
    "status": "booked",
    "phone_masked": "******2345",
    "created_at": "2026-11-28T09:15:00Z",
    "cancelled_at": null
  }
]
```

#### GET /voice/calls/stats

`200`
```json
{
  "total_calls": 14,
  "bookings": 6,
  "cancellations": 2,
  "avg_duration_ms": 91000,
  "outcomes": {"booked": 6, "cancelled": 2, "info_only": 4, "abandoned": 1, "error": 1}
}
```
With no calls: all numbers `0`, `outcomes` is `{}`.

### 2.2 Service-only endpoints (header `X-Service-Token`)

All of these return `401` if the token is missing or wrong.

#### POST /appointments

Request
```json
{"slot_id": 57, "phone": "+91 98480 12345", "patient_name": "Ravi", "call_id": "0b6f2c1e-6a43-4f0e-9d2b-1c5a8e7d3f10"}
```
`patient_name` and `call_id` are optional.

`201`
```json
{
  "id": 12,
  "doctor_name": "Dr. Vikram Nair",
  "speciality": "Cardiology",
  "start_time": "2026-12-02T05:00:00Z",
  "phone_masked": "******2345"
}
```

| Status | When |
|---|---|
| 201 | booked, slot set to `booked` |
| 401 | missing or wrong token |
| 404 | slot not found |
| 409 | slot already booked, or the partial unique index raised an `IntegrityError` (race condition) |
| 422 | invalid phone, or slot start time is in the past |

The backend must catch the `IntegrityError` from the partial unique index
on `appointments(slot_id) WHERE status = 'booked'`, roll back, and return
`409` with the same body as a normal "slot already booked" (never a 500).

#### POST /appointments/lookup

Service-only. It uses POST with a JSON body so the phone is never in a URL
(there is no GET lookup by phone).

Request
```json
{"phone": "9848012345"}
```

Returns active appointments only: `status = 'booked'` and start time in
the future, sorted by start time. Response items include `phone_masked`,
never the full phone.

`200`
```json
[
  {
    "id": 12,
    "doctor_name": "Dr. Vikram Nair",
    "speciality": "Cardiology",
    "start_time": "2026-12-02T05:00:00Z",
    "status": "booked",
    "phone_masked": "******2345"
  }
]
```
Empty list `[]` when none. `401` bad token. `422` invalid phone (or
missing `phone`).

#### POST /appointments/{id}/cancel

Request
```json
{"phone": "9848012345"}
```

`200` **[added body]**
```json
{"id": 12, "status": "cancelled", "cancelled_at": "2026-11-28T10:02:00Z"}
```
The slot goes back to `open`.

| Status | When |
|---|---|
| 200 | cancelled, slot reopened |
| 401 | missing or wrong token |
| 403 | phone does not match the appointment |
| 404 | appointment not found |
| 409 | appointment already cancelled **[added]** |
| 422 | invalid phone |

#### POST /voice/calls

Request
```json
{"id": "0b6f2c1e-6a43-4f0e-9d2b-1c5a8e7d3f10", "started_at": "2026-11-28T10:00:00Z"}
```
`201` **[added body]** `{"id": "0b6f2c1e-6a43-4f0e-9d2b-1c5a8e7d3f10"}`.
`401` bad token. `409` id already exists **[added]**. `422` bad body.

#### PATCH /voice/calls/{id}

Request (`avg_llm_ms` and `avg_tts_ms` optional)
```json
{
  "ended_at": "2026-11-28T10:02:30Z",
  "duration_ms": 150000,
  "turns": 11,
  "tools_used": {"check_doctor_availability": 2, "book_appointment": 1},
  "outcome": "booked",
  "avg_llm_ms": 820,
  "avg_tts_ms": 310
}
```
`200` **[added body]** `{"id": "0b6f2c1e-6a43-4f0e-9d2b-1c5a8e7d3f10", "outcome": "booked"}`.
`401` bad token. `404` call not found. `422` bad body or bad `outcome`.

### 2.3 Existing endpoint, reused (no change)

#### POST /ask

Request
```json
{"question": "What are the ICU visiting hours?", "mode": "parent_child", "top_k": 3}
```
Voice always sends `mode: "parent_child"` and `top_k: 3`.
Response is the existing `/ask` response (answer plus cited sources).
Do not modify it.

---

## 3. Voice tools (the 6 names the LLM sees)

Tools are defined in `voice/app/tools.py`. State lives in `CallSession`
(`call_id`, `started_at`, `pending_phone`, `confirmed_phone`,
`tools_used`, `turns`, `outcome`).

Every tool returns a short plain-text string for the LLM to speak from.
No JSON, no markdown. Text below is the required meaning. Exact wording
may differ slightly, but the quoted parts are fixed.
Each call increments `tools_used[name]` and sends a `tool_started` event
(Section 4) before any backend call.

**Date and time rule:** the weekday and the spoken date and time
(Asia/Kolkata, e.g. `Wednesday 2 Dec, 10:30 AM`) are always formatted in
code by one helper in `voice/app/`, from the UTC `start_time`. The LLM
never works out a weekday or converts a time zone. Tool return text always
carries the ready-made string, and the prompt tells the LLM to repeat it
as given.

### 3.1 set_caller_phone

| Arg | Type | Required |
|---|---|---|
| phone | string | yes |

Behaviour: normalize (Section 0).
- Invalid -> return: `That number is not valid. It must be a 10 digit Indian mobile number. Ask the caller to say it again.`
  `pending_phone` unchanged.
- Valid -> store `pending_phone`, return: `Number saved for confirmation. Read it back to the caller as: 98480 12345. Then wait for a clear yes or no, and call confirm_caller_phone.`

### 3.2 confirm_caller_phone

| Arg | Type | Required |
|---|---|---|
| confirmed | boolean | yes |

Behaviour:
- No `pending_phone` -> return: `There is no number to confirm. Ask for the phone number first.`
- `true` -> `confirmed_phone = pending_phone`, return: `Phone number confirmed.`
- `false` -> clear `pending_phone` and `confirmed_phone`, return: `Number cleared. Ask the caller to say the number again.`

### 3.3 check_doctor_availability

| Arg | Type | Required |
|---|---|---|
| speciality | string | no |
| doctor_name | string | no |
| date | string `YYYY-MM-DD` | no |

Behaviour: calls `GET /slots` with `status=open` (plus `speciality`,
`date`, and `doctor_id` found from `GET /doctors` when `doctor_name` is
given). Does not need a confirmed phone.
- Returns at most 5 slots, one per line, in short spoken form with the
  slot id:
  `Slot 57: Dr. Vikram Nair, Cardiology, Wednesday 2 Dec, 10:30 AM.`
- None found -> `No open slots found for that request. Offer another day or speciality.`
- Doctor name not found -> `No doctor with that name. Ask the caller to choose a speciality instead.` **[added]**
- Backend error -> `The booking system is not reachable right now. Apologise and offer to try again.` **[added]**

### 3.4 book_appointment

| Arg | Type | Required |
|---|---|---|
| slot_id | integer | yes |
| patient_name | string | no |

Behaviour:
- `confirmed_phone` empty -> REFUSE in code, no backend call. Return:
  `Cannot book yet. Confirm the phone number first.`
- Calls `POST /appointments` with `confirmed_phone` and `call_id`.
- `201` -> return: `Booked. Dr. Vikram Nair, Cardiology, Wednesday 2 Dec, 10:30 AM. Repeat the doctor, date and time to the caller.`
  Emit `booking_created`. Set `outcome = booked`.
- `409` -> return: `That slot was just taken. Say sorry and offer the next open slots.`
- `404` -> `That slot does not exist. Check availability again.`
- `422` -> `That slot cannot be booked. It may be in the past. Check availability again.`
- Other error -> same text as 3.3 backend error.

### 3.5 cancel_appointment

| Arg | Type | Required |
|---|---|---|
| appointment_id | integer | no |

Behaviour:
- `confirmed_phone` empty -> REFUSE in code, no backend call. Return:
  `Cannot cancel yet. Confirm the phone number first.`
- No `appointment_id`: calls `POST /appointments/lookup` with
  `{"phone": confirmed_phone}`.
  - 0 found -> `No active appointments found for this number.`
  - 1 found -> `One appointment found: id 12, Dr. Vikram Nair, Cardiology, Wednesday 2 Dec, 10:30 AM. Ask the caller: Shall I cancel this? After a clear yes, call cancel_appointment again with appointment_id 12.`
  - Many found -> `Several appointments found: id 12, Dr. ..., ...; id 15, Dr. ..., .... Ask which one to cancel.`
- With `appointment_id`: calls `POST /appointments/{id}/cancel` with
  `confirmed_phone`.
  - `200` -> return: `Appointment cancelled.` Emit `booking_cancelled`. Set `outcome = cancelled`.
  - `403` -> `That appointment does not belong to this number.`
  - `404` -> `Appointment not found.`
  - `409` -> `That appointment is already cancelled.` **[added]**

### 3.6 ask_hospital_policy

| Arg | Type | Required |
|---|---|---|
| question | string | yes |

Behaviour: `POST /ask` with `mode: "parent_child"`, `top_k: 3`. Does not
need a confirmed phone. The agent says a short filler ("Let me check the
policy") before the call.
- Answer found -> `Answer: <answer text>. Source: Visitor Policy, page 3.`
  (document name and page from the cited sources, up to 2 sources).
- Not found -> `The policy documents do not contain this information. Tell the caller you do not have it.`
- Backend error -> same text as 3.3 backend error.
- Does not set the outcome by itself (see the outcome rule below).

### Outcome rule for voice_calls

- `abandoned`: zero caller speech turns.
- `info_only`: the caller spoke, but no booking or cancel succeeded.
- `booked` or `cancelled`: the latest successful action.
- `error`: unhandled failure.

---

## 4. Browser events (data channel, voice -> browser)

Custom server events sent through the RTVI processor on the WebRTC data
channel. Names and payloads are fixed.

| Event | Payload | When |
|---|---|---|
| `call_state` | `{"state": "connected"}` or `{"state": "ended"}` | call starts / call ends (caller hangup, idle timeout, max length) |
| `booking_created` | `{"appointment_id": 12, "doctor_name": "Dr. Vikram Nair", "speciality": "Cardiology", "start_time": "2026-12-02T05:00:00Z"}` | after `POST /appointments` returns 201 |
| `booking_cancelled` | `{"appointment_id": 12}` | after cancel returns 200 |
| `tool_started` | `{"name": "check_doctor_availability"}` | when any tool handler starts; `name` is one of the 6 tool names |

Rules:
- Payloads never contain phone numbers or transcript text.
- Browser reaction: on `booking_created` or `booking_cancelled`, refetch
  `GET /appointments` and `GET /slots`, highlight the changed row for
  3 seconds. On `booking_created`, show the booking confirmation card.
  On `tool_started`, show a chip such as "Checking availability...".
- Frontend maps `tool_started.name` to chip text:
  `check_doctor_availability` -> "Checking availability...",
  `book_appointment` -> "Booking...",
  `cancel_appointment` -> "Cancelling...",
  `ask_hospital_policy` -> "Checking the policy...",
  `set_caller_phone` / `confirm_caller_phone` -> no chip **[added]**.

### Transcript (RTVI messages, not custom)

Live transcript uses the standard RTVI user and bot transcript messages,
interim and final. Transcript text is shown in the browser only and is
never stored on the server.

The exact RTVI message names depend on the installed Pipecat version.
The voice-pipeline agent must read the installed source and write them
in the append-only section below.

---

## 5. Voice implementation notes

_(Append-only. To be filled by the voice-pipeline agent: exact Pipecat
class names, RTVI message names, and the `POST /api/offer` request and
response shape actually used.)_

### 5.1 Pinned versions (read from the INSTALLED source in `voice/.venv`)

`pipecat-ai[elevenlabs,google,silero,webrtc]==1.17.0` (RTVI protocol
2.4.0), `fastapi==0.163.1`, `uvicorn==0.54.0`, `httpx==0.29.0`,
`pytest==9.2.0`, `respx==0.23.1`. Voice uses its own venv (`voice/.venv`);
backend pins are untouched.

### 5.2 Pipecat classes actually used (all new-style `settings=`, no `params=`/`InputParams`)

| Role | Class (module) |
|---|---|
| Transport | `SmallWebRTCTransport(webrtc_connection, TransportParams(audio_in_enabled=True, audio_out_enabled=True))` (`pipecat.transports.smallwebrtc.transport`, `pipecat.transports.base_transport`) |
| Offer handling | `SmallWebRTCRequestHandler.handle_web_request(request, callback)` and `.handle_patch_request(...)`, request types `SmallWebRTCRequest`, `SmallWebRTCPatchRequest` (`pipecat.transports.smallwebrtc.request_handler`); the callback receives a `SmallWebRTCConnection` |
| VAD | `SileroVADAnalyzer()` (`pipecat.audio.vad.silero`), passed as `LLMUserAggregatorParams(vad_analyzer=...)`, NOT in `TransportParams` |
| STT | `ElevenLabsRealtimeSTTService(api_key=..., settings=ElevenLabsRealtimeSTTService.Settings(language=Language.EN))`, default model `scribe_v2_realtime`, commit strategy manual (Pipecat VAD commits) |
| TTS | `ElevenLabsTTSService(api_key=..., settings=ElevenLabsTTSService.Settings(voice=<ELEVENLABS_VOICE_ID>))`, default model `eleven_flash_v2_5` (WebSocket streaming) |
| LLM | `GoogleLLMService(api_key=GEMINI_API_KEY, settings=GoogleLLMService.Settings(model=<VOICE_LLM_MODEL>, system_instruction=<prompt>, temperature=0.3))`. The library default model is `gemini-3.6-flash`; we always pass `VOICE_LLM_MODEL` (default `gemini-2.5-flash`) |
| Tools | `FunctionSchema(name, description, properties, required, handler=...)` collected in `ToolsSchema(standard_tools=[...])` and passed to `LLMContext(messages, tools=...)`. Handlers are registered automatically (no `register_function` call). Handler signature: `async def handler(params: FunctionCallParams)`; the result goes out with `await params.result_callback(text)` |
| Context | `LLMContext`, `LLMContextAggregatorPair(context, user_params=LLMUserAggregatorParams(vad_analyzer=..., user_idle_timeout=20))` (`pipecat.processors.aggregators.llm_context`, `...llm_response_universal`) |
| Run | `PipelineWorker(Pipeline([...]), params=PipelineParams(enable_metrics=True), idle_timeout_secs=None)` and `WorkerRunner(handle_sigint=False)` with `await runner.add_workers(worker); await runner.run()`. `PipelineTask` and `PipelineRunner` are deprecated aliases in 1.17 and are not used |
| RTVI | `PipelineWorker` adds `RTVIProcessor` and its `RTVIObserver` by itself (`enable_rtvi` defaults on); reached as `worker.rtvi` |
| Metrics | `MetricsFrame` with `TTFBMetricsData` (`pipecat.metrics.metrics`), read by a small `CallMonitor(FrameProcessor)` at the end of the pipeline. LLM and TTS TTFB are averaged into `avg_llm_ms` and `avg_tts_ms` |

Pipeline order: `transport.input() -> ElevenLabsRealtimeSTTService ->
user aggregator -> GoogleLLMService -> ElevenLabsTTSService -> CallMonitor
-> transport.output() -> assistant aggregator`.

Voice-side event handlers used: `worker.rtvi` `on_client_ready` (starts the
call: logs `POST /voice/calls`, sends `call_state connected`, runs the
greeting), transport `on_client_disconnected` (cancels the worker),
user aggregator `on_user_turn_started`, `on_user_turn_stopped` (counts a
speech turn only when the turn text is non-empty; the text is not stored),
`on_user_turn_idle`, and worker `on_pipeline_finished` (PATCH call summary).
The browser client must therefore be an RTVI client (it must send
`client-ready`; the Pipecat JS client does this by itself).

### 5.3 Custom events (Section 4) over RTVI

Sent with `await worker.rtvi.send_server_message(data)`. On the data channel
the browser receives the RTVI envelope:

```json
{"label": "rtvi-ai", "type": "server-message",
 "data": {"event": "booking_created", "payload": {"appointment_id": 12, "doctor_name": "Dr. Vikram Nair", "speciality": "Cardiology", "start_time": "2026-12-02T05:00:00Z"}}}
```

`data.event` is one of `call_state`, `booking_created`, `booking_cancelled`,
`tool_started`. `data.payload` is exactly the payload from Section 4.
(The contract fixed event names and payloads but not this envelope;
`{"event", "payload"}` inside `data` is the shape implemented.)
In the Pipecat JS client this arrives in the `onServerMessage` callback
(RTVI event `server-message`).

### 5.4 Transcript messages (standard RTVI, installed protocol 2.4.0)

- User speech: `user-input`, `data = {text, input_type: "transcription",
  final: bool, timestamp, user_id}`. Interim results have `final: false`.
  Newer message, sent to all clients.
- Bot speech: `bot-output`, `data = {text, output_type, will_be_spoken,
  spoken_status: "new" | "in-progress" | "completed",
  spoken_progress?: {accumulated_text, remaining_text}, segment_id}`
  (2.x clients). 1.x clients get the same message with `spoken: bool`.
- Deprecated but still emitted with default observer params:
  `user-transcription` (`{text, user_id, timestamp, final}`, deprecated
  since 1.13.0) and `bot-transcription` (`{text}`, deprecated since
  1.17.0). The frontend should use `user-input` and `bot-output` and ignore
  the deprecated pair to avoid showing text twice.
- Other useful messages already sent by the observer: `bot-ready`,
  `user-started-speaking`, `user-stopped-speaking`, `bot-started-speaking`,
  `bot-stopped-speaking`, `bot-tts-started`, `bot-tts-stopped`, `metrics`.

### 5.5 POST /api/offer (voice service, port 7860)

Same shape as Pipecat's own runner (`SmallWebRTCRequest`):

Request `POST /api/offer`
```json
{"sdp": "<browser SDP offer>", "type": "offer", "pc_id": null, "restart_pc": null, "request_data": null}
```
`pc_id`, `restart_pc` and `request_data` (also accepted as `requestData`)
are optional. Response `200`
```json
{"sdp": "<SDP answer>", "type": "answer", "pc_id": "<peer connection id>"}
```
The bot is started in the background when the offer is accepted. `503`
with `{"detail": "Missing env vars: ..."}` (names only) if
`ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` or `GEMINI_API_KEY` is not set.

Request `PATCH /api/offer` (trickle ICE)
```json
{"pc_id": "<id>", "candidates": [{"candidate": "<sdp line>", "sdp_mid": "0", "sdp_mline_index": 0}]}
```
Response `200` `{"status": "success"}`; `404` if the `pc_id` is unknown.

`GET /health` -> `{"status": "ok" | "degraded", "missing_env": [<names>]}`.
CORS origins from `VOICE_CORS_ORIGINS` (default `http://localhost:5173`,
`http://127.0.0.1:5173`, `http://localhost`, `http://localhost:80`).
Voice also reads `VOICE_PORT` (default 7860). The Gemini key is read from
`GEMINI_API_KEY` (same variable as the backend).

### 5.6 Behaviour details not spelled out above

- Idle: `user_idle_timeout=20`. First idle: agent says "Are you still
  there?". If another 20 s pass after that, it says goodbye and ends the
  call (about 40 s total). Any caller speech resets the counter.
- Max length `VOICE_MAX_CALL_SECONDS`: goodbye, `call_state ended`,
  `EndFrame`.
- Every call: `POST /voice/calls` at `on_client_ready`; `PATCH
  /voice/calls/{id}` once when the pipeline finishes (also on hangup).
  Failures of the call log never stop the call.
- `tool_started` is also sent when a tool refuses (for example `book_appointment`
  before the phone is confirmed), because the contract says it is sent
  "before any backend call" for every call.
- Extra tool texts **[added]**: `check_doctor_availability` with a bad
  `date` returns `That date is not valid. Ask the caller for the day again.`
  with no backend call.
- Policy source names are made speakable in code from the cited
  `document` and `pages`: `visitor_policy.pdf` + `p. 3` becomes
  `Visitor Policy, page 3`. Citation tags like `[S1]` are removed from the
  answer text. "Not found" is detected from the backend text
  `The answer was not found in the provided hospital documentation.` or an
  empty source list.
