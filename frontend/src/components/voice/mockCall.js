/**
 * DEV-ONLY mock call. Feeds callback-shaped data (same shapes as contract
 * 5.3 and 5.4) into the same parser the real call uses. Loaded with a dynamic
 * import behind import.meta.env.DEV, so it is dropped from production builds.
 * Synthetic text only.
 */

const IST_OFFSET_MS = 5.5 * 60 * 60 * 1000;

const tomorrow1030Ist = () => {
  const istNow = new Date(Date.now() + IST_OFFSET_MS);
  return new Date(
    Date.UTC(istNow.getUTCFullYear(), istNow.getUTCMonth(), istNow.getUTCDate() + 1, 5, 0, 0, 0)
  ).toISOString();
};

const server = (event, payload) => ['serverMessage', { event, payload }];
const user = (text, final) => ['userInput', { text, input_type: 'transcription', final }];

/** One bot sentence as the voice service sends it: new, then word items, then completed. */
const bot = (text, id) => [
  ['botOutput', { text, output_type: 'sentence', will_be_spoken: true, spoken_status: 'new', segment_id: id }],
  ['botOutput', { text: text.split(' ')[0], output_type: 'word', will_be_spoken: true, segment_id: id }],
  ['botOutput', { text, output_type: 'sentence', will_be_spoken: true, spoken_status: 'completed', segment_id: id }],
];

export function runMockCall(feed) {
  const steps = [
    [300, ...server('call_state', { state: 'connected' })],
    ...bot('Hello, this is the front desk. How can I help?', 1).map((m, i) => [900 + i * 100, ...m]),
    [1800, ...user('I need a', false)],
    [2200, ...user('I need a cardiology appointment', false)],
    [2700, ...user('I need a cardiology appointment tomorrow.', true)],
    [3000, ...server('tool_started', { name: 'check_doctor_availability' })],
    ...bot('Dr. Vikram Nair has a slot tomorrow at 10:30 AM. Shall I book it?', 2).map((m, i) => [
      4500 + i * 100,
      ...m,
    ]),
    [5500, ...user('Yes please.', true)],
    [5800, ...server('tool_started', { name: 'book_appointment' })],
    [
      6800,
      ...server('booking_created', {
        appointment_id: 0,
        doctor_name: 'Dr. Vikram Nair',
        speciality: 'Cardiology',
        start_time: tomorrow1030Ist(),
      }),
    ],
    ...bot('Done. Your appointment is booked.', 3).map((m, i) => [7200 + i * 100, ...m]),
    [9500, ...server('call_state', { state: 'ended' })],
  ];
  const timers = steps.map(([ms, source, data]) => setTimeout(() => feed(source, data), ms));
  return () => timers.forEach(clearTimeout);
}
