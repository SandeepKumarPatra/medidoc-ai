/**
 * Call tones generated with Web Audio. No audio files.
 * Call these from a click handler so the browser allows sound.
 */

let ctx = null;

function getCtx() {
  if (!ctx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    ctx = new AC();
  }
  if (ctx.state === 'suspended') ctx.resume();
  return ctx;
}

/** Play one tone made of one or more frequencies. */
function tone(freqs, startOffset, duration, volume = 0.08) {
  const c = getCtx();
  if (!c) return;
  const t0 = c.currentTime + startOffset;
  const gain = c.createGain();
  gain.gain.setValueAtTime(0, t0);
  gain.gain.linearRampToValueAtTime(volume, t0 + 0.02);
  gain.gain.setValueAtTime(volume, t0 + duration - 0.05);
  gain.gain.linearRampToValueAtTime(0, t0 + duration);
  gain.connect(c.destination);
  freqs.forEach((f) => {
    const osc = c.createOscillator();
    osc.type = 'sine';
    osc.frequency.value = f;
    osc.connect(gain);
    osc.start(t0);
    osc.stop(t0 + duration + 0.02);
  });
}

/** Start a repeating ring tone. Returns a function that stops it. */
export function startRing() {
  const ring = () => {
    tone([440, 480], 0, 0.8);
    tone([440, 480], 1.0, 0.8);
  };
  ring();
  const id = setInterval(ring, 4000);
  return () => clearInterval(id);
}

/** Short falling two-note tone when a call ends. */
export function playEndTone() {
  tone([480], 0, 0.18);
  tone([380], 0.22, 0.28);
}
