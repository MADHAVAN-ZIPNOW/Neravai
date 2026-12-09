import { useEffect, useRef, useState } from 'react';
import { APP_HOME, downloadText, shareLink, type ShareTarget } from '../lib/export-chat';

interface Props {
  title: string;
  transcript: string;
  disabled: boolean;
  onDone: (message: string) => void;
  onExport: () => void;
}

const APPS: { id: ShareTarget; label: string; color: string; glyph: string }[] = [
  { id: 'whatsapp', label: 'WhatsApp', color: '#25d366', glyph: 'W' },
  { id: 'telegram', label: 'Telegram', color: '#229ed9', glyph: 'T' },
  { id: 'instagram', label: 'Instagram', color: '#e1306c', glyph: 'I' },
  { id: 'email', label: 'Email', color: '#0f6cbd', glyph: '@' },
];

function ShareGlyph() {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M10 12.5V3m0 0L6.5 6.5M10 3l3.5 3.5M4.5 10v5.5a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1V10" />
    </svg>
  );
}

/** Share icon for the chat header: opens a list of apps; the chosen app receives the whole conversation as text. */
export function ShareMenu({ title, transcript, disabled, onDone, onExport }: Props) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc); };
  }, [open]);

  const copy = async (): Promise<boolean> => {
    try { await navigator.clipboard.writeText(transcript); return true; } catch { return false; }
  };

  const shareTo = async (target: ShareTarget) => {
    setOpen(false);
    const link = shareLink(target, title, transcript);
    if (link) {
      window.open(link, '_blank', 'noopener');
      onDone(`Opened ${APPS.find((a) => a.id === target)?.label} with the chat.`);
      return;
    }
    const copied = await copy();
    window.open(APP_HOME[target], '_blank', 'noopener');
    onDone(copied ? 'The chat is copied. Paste it into the message.' : 'Could not copy the chat. Use Download instead.');
  };

  const more = async () => {
    setOpen(false);
    try { await navigator.share({ title, text: transcript }); } catch { /* cancelled */ }
  };

  const canNativeShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function';
  const item = 'flex w-full items-center gap-3 px-3 py-2 text-left text-[13px] text-[#201f1e] hover:bg-[#f5f5f5]';

  return (
    <div ref={root} className="relative">
      <button type="button" disabled={disabled} onClick={() => setOpen((v) => !v)} title="Share chat" aria-label="Share chat" aria-haspopup="menu" aria-expanded={open}
        className="flex h-8 w-8 items-center justify-center rounded text-[#424242] hover:bg-[#f5f5f5] active:bg-[#e0e0e0] disabled:cursor-not-allowed disabled:opacity-40">
        <ShareGlyph />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-full z-30 mt-1 w-64 overflow-hidden rounded-lg border border-[#e1dfdd] bg-white py-1 shadow-[0_6px_18px_rgba(0,0,0,0.14)]">
          <p className="px-3 pb-1 pt-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#8a8886]">Share chat via</p>
          {APPS.map((app) => (
            <button key={app.id} type="button" role="menuitem" className={item} onClick={() => void shareTo(app.id)}>
              <span className="flex h-6 w-6 items-center justify-center rounded-full text-[12px] font-bold text-white" style={{ background: app.color }} aria-hidden>{app.glyph}</span>
              {app.label}
            </button>
          ))}
          <div className="my-1 border-t border-[#edebe9]" />
          <button type="button" role="menuitem" className={item} onClick={() => { setOpen(false); onExport(); }}>
            <span className="w-6 text-center" aria-hidden>⇩</span>Export as PDF, Word or CSV…
          </button>
          <button type="button" role="menuitem" className={item} onClick={() => { setOpen(false); void copy().then((ok) => onDone(ok ? 'Chat copied.' : 'Could not copy the chat.')); }}>
            <span className="w-6 text-center" aria-hidden>⧉</span>Copy text
          </button>
          <button type="button" role="menuitem" className={item} onClick={() => { setOpen(false); downloadText('lawyer-ai-chat.txt', transcript); }}>
            <span className="w-6 text-center" aria-hidden>↓</span>Download .txt
          </button>
          {canNativeShare && (
            <button type="button" role="menuitem" className={item} onClick={() => void more()}>
              <span className="w-6 text-center" aria-hidden>…</span>More apps
            </button>
          )}
        </div>
      )}
    </div>
  );
}
