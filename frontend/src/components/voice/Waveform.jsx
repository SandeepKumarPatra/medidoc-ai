import React, { useEffect, useRef } from 'react';

const BARS = 24;

/**
 * Bars driven by a Web Audio AnalyserNode.
 * With no analyser (mock call) it shows a gentle fake motion.
 */
export default function Waveform({ analyser, active }) {
  const barsRef = useRef([]);

  useEffect(() => {
    let raf;
    const data = analyser ? new Uint8Array(analyser.frequencyBinCount) : null;
    const tick = (t) => {
      if (data) analyser.getByteFrequencyData(data);
      barsRef.current.forEach((el, i) => {
        if (!el) return;
        let v;
        if (!active) v = 0.05;
        else if (data) v = Math.max(0.05, data[Math.floor((i / BARS) * data.length * 0.7)] / 255);
        else v = 0.15 + 0.35 * Math.abs(Math.sin(t / 220 + i * 0.6));
        el.style.transform = `scaleY(${v})`;
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [analyser, active]);

  return (
    <div className="flex items-center justify-center gap-[3px] h-14" aria-hidden="true">
      {Array.from({ length: BARS }).map((_, i) => (
        <div
          key={i}
          ref={(el) => {
            barsRef.current[i] = el;
          }}
          className="w-1 h-full rounded-full bg-brand-400 origin-center transition-transform duration-75"
          style={{ transform: 'scaleY(0.05)' }}
        />
      ))}
    </div>
  );
}
