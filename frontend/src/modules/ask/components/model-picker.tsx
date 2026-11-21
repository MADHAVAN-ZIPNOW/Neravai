import { useEffect, useRef, useState } from 'react';
import { LABELS, text } from '../labels';
import type { ModelChoice } from '../types';

interface ModelPickerProps {
  models: ModelChoice[];
  value: string | null;
  onChange: (id: string) => void;
  disabled?: boolean;
}

/** Which Claude model answers. Opens upwards from the composer; Esc or a click outside closes it. */
export function ModelPicker({ models, value, onChange, disabled }: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const current = models.find((m) => m.id === value) ?? models[0];

  useEffect(() => {
    if (!open) return undefined;
    const close = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  if (!current) return null;
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex h-8 items-center gap-1.5 rounded-full border border-[#c8c6c4] bg-white px-3 text-xs font-medium text-[#323130] hover:bg-[#f3f2f1] disabled:opacity-50"
      >
        <span className="text-[#605e5c]">{text(LABELS.model)}</span>
        <span className="text-[#201f1e]">{current.label.replace(/^Claude\s+/i, '')}</span>
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden><path d="M2 3.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>
      </button>
      {open && (
        <ul role="listbox" className="absolute bottom-10 left-0 z-20 w-72 overflow-hidden rounded-xl border border-[#e1dfdd] bg-white py-1 shadow-lg">
          {models.map((m) => (
            <li key={m.id ?? m.label} role="option" aria-selected={m.id === current.id}>
              <button
                type="button"
                onClick={() => {
                  if (m.id) onChange(m.id);
                  setOpen(false);
                }}
                className={`flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-[#f3f2f1] ${m.id === current.id ? 'bg-[#eff6fc]' : ''}`}
              >
                <span className="mt-0.5 w-3 text-[#0078d4]">{m.id === current.id ? '✓' : ''}</span>
                <span>
                  <span className="block text-sm font-medium text-[#201f1e]">{m.label}</span>
                  <span className="block text-xs text-[#605e5c]">{m.note}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
