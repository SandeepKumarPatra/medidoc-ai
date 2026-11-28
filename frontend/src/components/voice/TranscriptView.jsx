import React, { useEffect, useRef } from 'react';
import { TOOL_CHIPS } from './parseMessages';

/** Live transcript. Interim text is grey. Shows the tool chip at the bottom. */
export default function TranscriptView({ lines, tool }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [lines, tool]);

  const chip = tool ? TOOL_CHIPS[tool] : null;

  return (
    <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3 space-y-2 text-sm">
      {lines.length === 0 && <p className="text-center text-xs text-slate-500 pt-4">Say hello.</p>}
      {lines.map((l) => (
        <div key={l.id} className={`flex ${l.role === 'user' ? 'justify-end' : 'justify-start'}`}>
          <div
            className={`max-w-[85%] px-3 py-2 rounded-2xl leading-snug ${
              l.role === 'user' ? 'rounded-br-sm' : 'bg-slate-700 rounded-bl-sm'
            } ${
              l.role === 'user' ? (l.final ? 'bg-brand-600' : 'bg-slate-700') : ''
            } ${l.final ? 'text-white' : 'text-slate-400'}`}
          >
            {l.text}
          </div>
        </div>
      ))}
      {chip && (
        <div className="flex justify-start">
          <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 text-xs">
            <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" />
            {chip}
          </span>
        </div>
      )}
      <div ref={endRef} />
    </div>
  );
}
