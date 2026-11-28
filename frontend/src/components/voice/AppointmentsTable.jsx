import React from 'react';
import { formatIst } from './voiceApi';

/** Appointments table. Only phone_masked is ever shown. */
export default function AppointmentsTable({ appointments, highlighted, loading }) {
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 sm:p-6 space-y-4">
      <h3 className="text-sm font-bold text-slate-900">Appointments</h3>
      <div className="border border-slate-200 rounded-xl overflow-x-auto max-h-96 overflow-y-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider text-[10px] sticky top-0">
            <tr>
              <th className="px-3 py-2.5">Doctor</th>
              <th className="px-3 py-2.5">Time</th>
              <th className="px-3 py-2.5">Phone</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {appointments.map((a) => (
              <tr
                key={a.id}
                className={`transition-colors duration-700 ${
                  highlighted.has(`appt-${a.id}`) ? 'bg-amber-100' : 'hover:bg-slate-50/70'
                }`}
              >
                <td className="px-3 py-2.5 font-semibold text-slate-800">
                  {a.doctor_name}
                  <div className="text-[10px] font-normal text-slate-500">{a.speciality}</div>
                </td>
                <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                  {formatIst(a.start_time)}
                </td>
                <td className="px-3 py-2.5 font-mono text-slate-600">{a.phone_masked}</td>
                <td className="px-3 py-2.5">
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border ${
                      a.status === 'booked'
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : 'bg-rose-50 text-rose-700 border-rose-200'
                    }`}
                  >
                    {a.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {appointments.length === 0 && (
          <p className="text-xs text-slate-500 p-4 text-center">{loading ? 'Loading...' : 'No appointments.'}</p>
        )}
      </div>
    </div>
  );
}
