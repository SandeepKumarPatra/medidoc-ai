import { useCallback, useEffect, useRef, useState } from 'react';
import { PipecatClient } from '@pipecat-ai/client-js';
import { SmallWebRTCTransport } from '@pipecat-ai/small-webrtc-transport';
import { parseMessage } from '../components/voice/parseMessages';
import { startRing, playEndTone } from '../lib/sounds';

const OFFER_URL = import.meta.env.VITE_VOICE_OFFER_URL || 'http://localhost:7860/api/offer';

/**
 * Phone call state for the Voice Desk.
 *
 * state: 'idle' | 'connecting' | 'connected' | 'ended'
 * onEvent(name, payload) is called for booking_created / booking_cancelled
 * so the screen can refetch and highlight rows.
 */
export default function useVoiceCall({ onEvent } = {}) {
  const [state, setState] = useState('idle');
  const [error, setError] = useState(null); // { kind: 'mic' | 'other', message }
  const [seconds, setSeconds] = useState(0);
  const [muted, setMuted] = useState(false);
  const [lines, setLines] = useState([]); // { id, role, text, final }
  const [tool, setTool] = useState(null); // chip text key (tool name)
  const [booking, setBooking] = useState(null);
  const [analyser, setAnalyser] = useState(null);
  const [isMock, setIsMock] = useState(false);

  const stateRef = useRef('idle');
  const clientRef = useRef(null);
  const stopRingRef = useRef(null);
  const audioElRef = useRef(null);
  const audioCtxRef = useRef(null);
  const analyserRef = useRef(null);
  const sourcesRef = useRef([]);
  const cancelMockRef = useRef(null);
  const onEventRef = useRef(onEvent);
  const lineId = useRef(0);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  const setCallState = useCallback((s) => {
    stateRef.current = s;
    setState(s);
  }, []);

  const stopRing = () => {
    if (stopRingRef.current) {
      stopRingRef.current();
      stopRingRef.current = null;
    }
  };

  const closeAudio = () => {
    sourcesRef.current.forEach((n) => n.disconnect());
    sourcesRef.current = [];
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    analyserRef.current = null;
    setAnalyser(null);
    if (audioElRef.current) {
      audioElRef.current.srcObject = null;
      audioElRef.current = null;
    }
  };

  /** Send a track into the shared analyser (waveform). */
  const addTrackToAnalyser = (track) => {
    if (!track) return;
    if (!audioCtxRef.current) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      audioCtxRef.current = new AC();
      const node = audioCtxRef.current.createAnalyser();
      node.fftSize = 128;
      analyserRef.current = node;
      setAnalyser(node);
    }
    const src = audioCtxRef.current.createMediaStreamSource(new MediaStream([track]));
    src.connect(analyserRef.current);
    sourcesRef.current.push(src);
  };

  const finish = useCallback(() => {
    if (stateRef.current === 'ended' || stateRef.current === 'idle') return;
    stopRing();
    if (cancelMockRef.current) {
      cancelMockRef.current();
      cancelMockRef.current = null;
    }
    playEndTone();
    setTool(null);
    setCallState('ended');
    closeAudio();
  }, [setCallState]);

  /** Single entry for everything coming from the call (real or mock). */
  const feed = useCallback(
    (source, data) => {
      const msg = parseMessage(source, data);
      if (!msg) return;

      if (msg.kind === 'transcript') {
        setLines((prev) => {
          const last = prev[prev.length - 1];
          // Update the open interim line of the same speaker instead of adding a new one.
          if (last && last.role === msg.role && !last.final) {
            return [...prev.slice(0, -1), { ...last, text: msg.text, final: msg.final }];
          }
          lineId.current += 1;
          return [...prev, { id: lineId.current, role: msg.role, text: msg.text, final: msg.final }];
        });
        return;
      }

      const { name, payload } = msg;
      if (name === 'call_state') {
        if (payload.state === 'connected') {
          stopRing();
          setCallState('connected');
        } else if (payload.state === 'ended') {
          finish();
        }
      } else if (name === 'tool_started') {
        setTool(payload.name || null);
      } else if (name === 'booking_created') {
        setTool(null);
        setBooking(payload);
        onEventRef.current?.(name, payload);
      } else if (name === 'booking_cancelled') {
        setTool(null);
        onEventRef.current?.(name, payload);
      }
    },
    [finish, setCallState]
  );

  const reset = () => {
    setError(null);
    setSeconds(0);
    setMuted(false);
    setLines([]);
    setTool(null);
    setBooking(null);
    setCallState('connecting');
  };

  const start = useCallback(async () => {
    if (stateRef.current === 'connecting' || stateRef.current === 'connected') return;
    reset();
    setIsMock(false);
    stopRingRef.current = startRing();

    // Ask for the mic first so a denial gives a clear message.
    try {
      const probe = await navigator.mediaDevices.getUserMedia({ audio: true });
      probe.getTracks().forEach((t) => t.stop());
    } catch (err) {
      stopRing();
      setCallState('idle');
      const denied = err?.name === 'NotAllowedError' || err?.name === 'SecurityError';
      setError({
        kind: denied ? 'mic' : 'other',
        message: denied
          ? 'Microphone access is blocked.'
          : 'No microphone found or it cannot be used.',
      });
      return;
    }

    try {
      const client = new PipecatClient({
        transport: new SmallWebRTCTransport(),
        enableMic: true,
        enableCam: false,
        callbacks: {
          onBotReady: () => feed('serverMessage', { event: 'call_state', payload: { state: 'connected' } }),
          onDisconnected: () => finish(),
          onServerMessage: (d) => feed('serverMessage', d),
          onUserInput: (d) => feed('userInput', d),
          onBotOutput: (d) => feed('botOutput', d),
          onError: () => {
            setError({ kind: 'other', message: 'Call error. Try again.' });
            finish();
          },
          onTrackStarted: (track, participant) => {
            if (track.kind !== 'audio') return;
            if (participant?.local) {
              addTrackToAnalyser(track);
            } else {
              // Play the bot voice and feed the waveform.
              const el = new Audio();
              el.autoplay = true;
              el.srcObject = new MediaStream([track]);
              audioElRef.current = el;
              addTrackToAnalyser(track);
            }
          },
        },
      });
      clientRef.current = client;
      await client.connect({ webrtcRequestParams: { endpoint: OFFER_URL } });
    } catch {
      stopRing();
      setError({ kind: 'other', message: 'Could not reach the voice service. Is it running?' });
      clientRef.current = null;
      setCallState('idle');
      closeAudio();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [feed, finish, setCallState]);

  /** Dev only: fake call, no mic and no voice service. */
  const startMock = useCallback(async () => {
    if (!import.meta.env.DEV) return;
    if (stateRef.current === 'connecting' || stateRef.current === 'connected') return;
    reset();
    setIsMock(true);
    stopRingRef.current = startRing();
    const { runMockCall } = await import('../components/voice/mockCall');
    cancelMockRef.current = runMockCall(feed);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [feed, setCallState]);

  const end = useCallback(async () => {
    const client = clientRef.current;
    clientRef.current = null;
    finish();
    if (client) {
      try {
        await client.disconnect();
      } catch {
        /* already closed */
      }
    }
  }, [finish]);

  const toggleMute = useCallback(() => {
    setMuted((m) => {
      const next = !m;
      clientRef.current?.enableMic(!next);
      return next;
    });
  }, []);

  /** Leave the ended screen. */
  const close = useCallback(() => setCallState('idle'), [setCallState]);

  // Timer
  useEffect(() => {
    if (state !== 'connected') return undefined;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [state]);

  // Cleanup on unmount
  useEffect(
    () => () => {
      stopRing();
      if (cancelMockRef.current) cancelMockRef.current();
      clientRef.current?.disconnect().catch(() => {});
      closeAudio();
    },
    []
  );

  return {
    state,
    error,
    seconds,
    muted,
    lines,
    tool,
    booking,
    analyser,
    isMock,
    start,
    startMock,
    end,
    close,
    toggleMute,
    clearError: () => setError(null),
  };
}
