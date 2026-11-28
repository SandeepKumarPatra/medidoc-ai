import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Phone, FlaskConical, MicOff, AlertCircle } from 'lucide-react';
import useVoiceCall from '../hooks/useVoiceCall';
import PhoneCall from '../components/voice/PhoneCall';
import DoctorsTable from '../components/voice/DoctorsTable';
import AppointmentsTable from '../components/voice/AppointmentsTable';
import { getDoctors, getSlots, getAppointments, getCallStats } from '../components/voice/voiceApi';

const HIGHLIGHT_MS = 3000;

export default function VoiceDesk() {
  const [specialities, setSpecialities] = useState([]);
  const [speciality, setSpeciality] = useState('');
  const [date, setDate] = useState('');
  const [slots, setSlots] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [highlighted, setHighlighted] = useState(new Set());

  const filtersRef = useRef({ speciality, date });
  const prevSlots = useRef(new Map());
  const prevAppts = useRef(new Map());

  useEffect(() => {
    filtersRef.current = { speciality, date };
  }, [speciality, date]);

  /** Refetch slots, appointments and stats. Returns ids that changed. */
  const refresh = useCallback(async () => {
    const { speciality: sp, date: dt } = filtersRef.current;
    try {
      const [s, a, st] = await Promise.all([
        getSlots({ speciality: sp, date: dt }),
        getAppointments(),
        getCallStats(),
      ]);
      const changed = new Set();
      if (prevSlots.current.size) {
        s.forEach((x) => {
          const old = prevSlots.current.get(x.id);
          if (old && old !== x.status) changed.add(`slot-${x.id}`);
        });
      }
      if (prevAppts.current.size) {
        a.forEach((x) => {
          const old = prevAppts.current.get(x.id);
          if (old === undefined || old !== x.status) changed.add(`appt-${x.id}`);
        });
      }
      prevSlots.current = new Map(s.map((x) => [x.id, x.status]));
      prevAppts.current = new Map(a.map((x) => [x.id, x.status]));
      setSlots(s);
      setAppointments(a);
      setStats(st);
      setError(null);
      return changed;
    } catch (err) {
      setError(err.message);
      return new Set();
    } finally {
      setLoading(false);
    }
  }, []);

  const flash = useCallback((ids) => {
    if (ids.size === 0) return;
    setHighlighted(ids);
    setTimeout(() => setHighlighted(new Set()), HIGHLIGHT_MS);
  }, []);

  const onEvent = useCallback(
    async (name, payload) => {
      const changed = await refresh();
      if (payload?.appointment_id) changed.add(`appt-${payload.appointment_id}`);
      flash(changed);
    },
    [refresh, flash]
  );

  const call = useVoiceCall({ onEvent });

  useEffect(() => {
    getDoctors()
      .then((d) => setSpecialities([...new Set(d.map((x) => x.speciality))].sort()))
      .catch(() => {});
  }, []);

  // Reload on filter change (first load too).
  useEffect(() => {
    refresh();
  }, [speciality, date, refresh]);

  const inCall = call.state === 'connecting' || call.state === 'connected';
  const avgSec = stats ? Math.round((stats.avg_duration_ms || 0) / 1000) : 0;

  return (
    <div className="flex-1 flex flex-col h-screen overflow-y-auto bg-slate-50">
      <header className="bg-white border-b border-slate-200 px-4 sm:px-8 py-5 shrink-0 shadow-sm">
        <h2 className="text-xl font-bold text-slate-900 tracking-tight">Voice Desk</h2>
        <p className="text-xs text-slate-500 mt-0.5">Front desk calls, doctors and appointments.</p>
      </header>

      <main className="flex-1 p-4 sm:p-8 max-w-6xl w-full mx-auto space-y-4">
        {error && (
          <div className="bg-rose-50 border border-rose-200 rounded-2xl p-4 flex items-start gap-3 text-rose-800 text-xs">
            <AlertCircle className="w-5 h-5 text-rose-600 shrink-0" />
            <p className="leading-relaxed break-words min-w-0">{error}</p>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {/* Right column first on mobile so the call button is visible */}
          <div className="lg:col-span-1 lg:order-2 space-y-4">
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
              <h3 className="text-sm font-bold text-slate-900">Try call</h3>
              <button
                onClick={call.start}
                disabled={inCall}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-sm font-semibold transition-colors disabled:opacity-50 cursor-pointer"
              >
                <Phone className="w-4 h-4" />
                Start call
              </button>
              {import.meta.env.DEV && (
                <button
                  onClick={call.startMock}
                  disabled={inCall}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl border border-dashed border-slate-300 text-slate-600 text-xs font-semibold hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                >
                  <FlaskConical className="w-3.5 h-3.5" />
                  Mock call (dev)
                </button>
              )}
              {call.error && (
                <div className="bg-rose-50 border border-rose-200 rounded-xl p-3 text-xs text-rose-800 space-y-1">
                  <div className="flex items-center gap-2 font-semibold">
                    {call.error.kind === 'mic' && <MicOff className="w-4 h-4" />}
                    {call.error.message}
                  </div>
                  {call.error.kind === 'mic' && (
                    <p className="leading-relaxed">
                      Click the lock icon next to the address bar, set Microphone to Allow, reload the
                      page and try again.
                    </p>
                  )}
                </div>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-3">
              <h3 className="text-sm font-bold text-slate-900">Call stats</h3>
              <div className="grid grid-cols-2 gap-3">
                <Stat label="Calls" value={stats?.total_calls ?? '-'} />
                <Stat label="Bookings" value={stats?.bookings ?? '-'} />
                <Stat label="Cancellations" value={stats?.cancellations ?? '-'} />
                <Stat label="Avg duration" value={stats ? `${avgSec}s` : '-'} />
              </div>
            </div>
          </div>

          <div className="lg:col-span-2 lg:order-1 space-y-4 min-w-0">
            <DoctorsTable
              slots={slots}
              specialities={specialities}
              speciality={speciality}
              date={date}
              onSpeciality={setSpeciality}
              onDate={setDate}
              highlighted={highlighted}
              loading={loading}
            />
            <AppointmentsTable appointments={appointments} highlighted={highlighted} loading={loading} />
          </div>
        </div>
      </main>

      <PhoneCall call={call} />
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="bg-slate-50 border border-slate-200 rounded-xl p-3">
      <div className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">{label}</div>
      <div className="text-xl font-bold text-slate-900 mt-1">{value}</div>
    </div>
  );
}
