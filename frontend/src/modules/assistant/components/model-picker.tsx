import { useEffect, useRef, useState } from 'react';
import { useUiLanguage } from '../../../hooks/ui-language';
import { CHAT_MODELS, type ChatModelId } from '../hooks/use-chat-model';

interface ModelPickerProps { value: ChatModelId; onChange: (id: ChatModelId) => void; disabled?: boolean }

/** "Model  Sonnet" pill that opens a Fluent-style list (check mark, name, one-line note) above the message box. */
export function ModelPicker({ value, onChange, disabled }: ModelPickerProps) {
  const language = useUiLanguage();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const current = CHAT_MODELS.find((m) => m.id === value) ?? CHAT_MODELS[0];

  useEffect(() => {
    if (!open) return;
    const onMouse = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onMouse);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onMouse); document.removeEventListener('keydown', onKey); };
  }, [open]);

  return (
    <div ref={root} className="relative">
      {open && (
        <ul role="listbox" aria-label="Model" className="absolute bottom-full left-0 z-20 mb-2 w-72 overflow-hidden rounded-lg border border-[#e1dfdd] bg-white py-1 shadow-[0_6px_18px_rgba(0,0,0,0.16)]">
          {CHAT_MODELS.map((m) => {
            const selected = m.id === value;
            return (
              <li key={m.id} role="option" aria-selected={selected}>
                <button type="button" onClick={() => { onChange(m.id); setOpen(false); }}
                  className={`flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-[#f3f2f1] ${selected ? 'bg-[#eff6fc]' : ''}`}>
                  <span className="mt-0.5 w-4 shrink-0 text-[#0078d4]" aria-hidden>{selected ? '✓' : ''}</span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-[#201f1e]">{m.label}</span>
                    <span className="block text-xs text-[#605e5c]">{m.note[language === 'ta' ? 'ta' : 'en']}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <button type="button" disabled={disabled} aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 rounded-full border border-[#c8c6c4] bg-white px-3 py-1 text-xs text-[#605e5c] hover:bg-[#f3f2f1] disabled:opacity-50">
        <span>{language === 'ta' ? 'மாதிரி' : 'Model'}</span>
        <span className="font-semibold text-[#201f1e]">{current.label.replace('Claude ', '')}</span>
        <svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M2.5 4.5 6 8l3.5-3.5" /></svg>
      </button>
    </div>
  );
}
