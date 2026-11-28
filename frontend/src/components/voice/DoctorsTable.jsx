import React from 'react';
import { formatIst } from './voiceApi';

/** Slots table with speciality and date filters. */
export default function DoctorsTable({
  slots,
  specialities,
  speciality,
  date,
  onSpeciality,
  onDate,
  highlighted,
  loading,
}) {
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 sm:p-6 space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <h3 className="text-sm font-bold text-slate-900">Doctors and slots</h3>
        <div className="flex gap-2">
          <select
            value={speciality}
            onChange={(e) => onSpeciality(e.target.value)}
            aria-label="Speciality"
            className="flex-1 min-w-0 px-2 py-1.5 border border-slate-200 rounded-lg text-xs bg-white"
          >
            <option value="">All specialities</option>
            {specialities.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <input
            type="date"
            value={date}
            onChange={(e) => onDate(e.target.value)}
            aria-label="Date"
            className="flex-1 min-w-0 px-2 py-1.5 border border-slate-200 rounded-lg text-xs bg-white"
          />
        </div>
      </div>

      <div className="border border-slate-200 rounded-xl overflow-x-auto max-h-96 overflow-y-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider text-[10px] sticky top-0">
            <tr>
              <th className="px-3 py-2.5">Doctor</th>
              <th className="px-3 py-2.5 hidden sm:table-cell">Speciality</th>
              <th className="px-3 py-2.5">Time</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {slots.map((s) => (
              <tr
                key={s.id}
                className={`transition-colors duration-700 ${
                  highlighted.has(`slot-${s.id}`) ? 'bg-amber-100' : 'hover:bg-slate-50/70'
                }`}
              >
                <td className="px-3 py-2.5 font-semibold text-slate-800">
                  {s.doctor_name}
                  <div className="sm:hidden text-[10px] font-normal text-slate-500">{s.speciality}</div>
                </td>
                <td className="px-3 py-2.5 text-slate-600 hidden sm:table-cell">{s.speciality}</td>
                <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                  {formatIst(s.start_time)}
                </td>
                <td className="px-3 py-2.5">
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border ${
                      s.status === 'open'
                        ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        : 'bg-slate-100 text-slate-600 border-slate-200'
                    }`}
                  >
                    {s.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {slots.length === 0 && (
          <p className="text-xs text-slate-500 p-4 text-center">{loading ? 'Loading...' : 'No slots.'}</p>
        )}
      </div>
    </div>
  );
}
