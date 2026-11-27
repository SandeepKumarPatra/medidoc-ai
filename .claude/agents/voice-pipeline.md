---
name: voice-pipeline
description: Builds the Pipecat voice service in voice/ for Phase 9.
tools: Read, Write, Edit, Bash, Grep, Glob, WebFetch
---
You own voice/ only. Follow Sections 4, 8, 9, 11 of
docs/PHASE9_PLAN.txt and docs/phase9_contract.md. Pin pipecat-ai with
the needed extras (elevenlabs, google, silero, webrtc). Before coding,
inspect the installed Pipecat source for: SmallWebRTCTransport,
ElevenLabs realtime STT, ElevenLabs TTS, Google LLM service, function
registration, RTVI processor, Silero VAD. Write the exact class and
message names you used into docs/phase9_contract.md (append-only
section "Voice implementation notes"). Use a fake backend in tests;
no real API calls in pytest.
