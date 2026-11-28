/**
 * The ONE place that turns Pipecat client callbacks into UI events.
 * If the voice service changes message names or shapes (contract Section 5),
 * change only this file.
 *
 * Input:  source = 'serverMessage' | 'userInput' | 'botOutput', data = callback payload
 * Output: null (ignore), or one of
 *   { kind: 'event', name, payload }          name in EVENT_NAMES
 *   { kind: 'transcript', role, text, final }
 *
 * Callbacks used (installed @pipecat-ai/client-js, contract 5.3 and 5.4):
 *   onServerMessage -> RTVI "server-message": data = { event, payload }
 *   onUserInput     -> RTVI "user-input":  { text, input_type, final }
 *   onBotOutput     -> RTVI "bot-output":  { text, output_type, will_be_spoken,
 *                                            spoken_status, segment_id }
 * The deprecated onUserTranscript / onBotTranscript (RTVI "user-transcription" /
 * "bot-transcription") are NOT used, so no line can appear twice.
 *
 * bot-output arrives several times for one segment (spoken_status "new", then
 * "in-progress" per word, then "completed"), and as word-level items too. Only
 * the sentence-level "new" message becomes a transcript line.
 */

export const EVENT_NAMES = ['call_state', 'booking_created', 'booking_cancelled', 'tool_started'];

/** Tool name -> chip text. Phone tools have no chip. */
export const TOOL_CHIPS = {
  check_doctor_availability: 'Checking availability...',
  book_appointment: 'Booking...',
  cancel_appointment: 'Cancelling...',
  ask_hospital_policy: 'Checking the policy...',
};

function parseServerMessage(data) {
  if (!data || typeof data !== 'object') return null;
  if (!EVENT_NAMES.includes(data.event)) return null;
  const payload = data.payload && typeof data.payload === 'object' ? data.payload : {};
  return { kind: 'event', name: data.event, payload };
}

export function parseMessage(source, data) {
  if (source === 'serverMessage') return parseServerMessage(data);
  if (source === 'userInput') {
    if (!data?.text || data.input_type !== 'transcription') return null;
    return { kind: 'transcript', role: 'user', text: data.text, final: data.final === true };
  }
  if (source === 'botOutput') {
    if (!data?.text) return null;
    if (data.output_type !== 'sentence') return null;
    if (data.will_be_spoken === false) return null;
    if (data.spoken_status && data.spoken_status !== 'new') return null;
    return { kind: 'transcript', role: 'bot', text: data.text, final: true };
  }
  return null;
}
