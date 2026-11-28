import React from 'react';
import { CheckCircle2 } from 'lucide-react';
import { formatIst } from './voiceApi';

/** Shown inside the phone after booking_created. No phone number here. */
export default function BookingCard({ booking }) {
  return (
    <div className="mx-4 mb-3 p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 flex items-start gap-3">
      <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
      <div className="min-w-0 text-xs">
        <div className="font-bold text-sm">Booked</div>
        <div className="truncate">
          {booking.doctor_name}
          {booking.speciality ? `, ${booking.speciality}` : ''}
        </div>
        <div className="font-mono text-[11px] text-emerald-700">{formatIst(booking.start_time)}</div>
      </div>
    </div>
  );
}
