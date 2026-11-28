import React, { useEffect, useState } from 'react';
import { Mic, MicOff, PhoneOff, X } from 'lucide-react';
import Waveform from './Waveform';
import TranscriptView from './TranscriptView';
import BookingCard from './BookingCard';

const fmt = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;

const STATUS_TEXT = {
  connecting: 'Calling...',
  connected: 'Connected',
  ended: 'Call ended',
};

/**
 * Phone-style call modal. Full screen on mobile, a phone frame on larger screens.
 * Renders nothing while idle; fades in and out with CSS.
 */
export default function PhoneCall({ call }) {
  const { state, seconds, muted, lines, tool, booking, analyser } = call;
  const open = state !== 'idle';
  const [shown, setShown] = useState(false);

  // Keep mounted for the fade-out.
  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    if (open) {
      setMounted(true);
      const id = requestAnimationFrame(() => setShown(true));
      return () => cancelAnimationFrame(id);
    }
    setShown(false);
    const id = setTimeout(() => setMounted(false), 250);
    return () => clearTimeout(id);
  }, [open]);

  if (!mounted) return null;

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center bg-slate-900/70 transition-opacity duration-200 ${
        shown ? 'opacity-100' : 'opacity-0'
      }`}
      role="dialog"
      aria-label="Phone call"
    >
      <div
        className={`flex flex-col w-full h-full sm:w-[360px] sm:h-[680px] sm:max-h-[92vh] sm:rounded-[2rem] bg-slate-900 text-white border border-slate-700 shadow-2xl overflow-hidden transition-all duration-300 ${
          shown ? 'translate-y-0 scale-100' : 'translate-y-6 scale-95'
        }`}
      >
        {/* Caller */}
        <div className="pt-8 pb-3 text-center shrink-0">
          <div className="mx-auto w-16 h-16 rounded-full bg-brand-600 flex items-center justify-center text-lg font-bold relative">
            FD
            {state === 'connecting' && (
              <span className="absolute inset-0 rounded-full border-2 border-brand-400 animate-ping" />
            )}
          </div>
          <div className="mt-3 font-semibold">MediDoc Front Desk</div>
          <div className="text-xs text-slate-400 mt-0.5 transition-colors">
            {state === 'connected' || state === 'ended' ? (
              <>
                {STATUS_TEXT[state]} <span className="font-mono">{fmt(seconds)}</span>
              </>
            ) : (
              STATUS_TEXT[state]
            )}
          </div>
        </div>

        <div className="shrink-0 px-6">
          <Waveform analyser={analyser} active={state === 'connected' && !muted} />
        </div>

        <TranscriptView lines={lines} tool={state === 'connected' ? tool : null} />

        {booking && <BookingCard booking={booking} />}

        {/* Controls */}
        <div className="shrink-0 flex items-center justify-center gap-6 py-5 border-t border-slate-800">
          {state === 'ended' ? (
            <button
              onClick={call.close}
              className="inline-flex items-center gap-2 px-5 py-3 rounded-full bg-slate-700 hover:bg-slate-600 text-sm font-semibold transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" />
              Close
            </button>
          ) : (
            <>
              <button
                onClick={call.toggleMute}
                disabled={state !== 'connected'}
                aria-label={muted ? 'Unmute' : 'Mute'}
                aria-pressed={muted}
                className={`w-14 h-14 rounded-full flex items-center justify-center transition-colors disabled:opacity-40 cursor-pointer ${
                  muted ? 'bg-white text-slate-900' : 'bg-slate-700 hover:bg-slate-600'
                }`}
              >
                {muted ? <MicOff className="w-6 h-6" /> : <Mic className="w-6 h-6" />}
              </button>
              <button
                onClick={call.end}
                aria-label="End call"
                className="w-14 h-14 rounded-full bg-rose-600 hover:bg-rose-500 flex items-center justify-center transition-colors cursor-pointer"
              >
                <PhoneOff className="w-6 h-6" />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
