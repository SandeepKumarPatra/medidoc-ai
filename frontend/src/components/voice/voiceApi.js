/**
 * Small fetch helpers for the Voice Desk (public GET endpoints only).
 * Same base URL variable as src/api/client.js.
 */

const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');

async function getJson(path, params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') qs.append(k, String(v));
  });
  const url = `${API_BASE_URL}${path}${qs.toString() ? `?${qs}` : ''}`;
  let res;
  try {
    res = await fetch(url);
  } catch {
    throw new Error(`Cannot reach backend at ${API_BASE_URL}.`);
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') detail = body.detail;
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  return res.json();
}

export const getDoctors = () => getJson('/doctors');
export const getSlots = (filters = {}) => getJson('/slots', filters);
export const getAppointments = () => getJson('/appointments', { limit: 50 });
export const getCallStats = () => getJson('/voice/calls/stats');

/** Format an ISO UTC string in Asia/Kolkata. */
export function formatIst(iso) {
  if (!iso) return '-';
  return new Date(iso).toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  });
}
