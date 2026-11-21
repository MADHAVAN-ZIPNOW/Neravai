import { useEffect, useRef, useState, type FormEvent } from 'react';
import { setUiLanguage, useUiLanguage } from '../../../hooks/ui-language';
import { useSpeechInput } from '../../assistant/hooks/use-speech-input';
import { LABELS, text, type Label } from '../labels';
import type { ModelChoice } from '../types';
import { ModelPicker } from './model-picker';

const MAX_LENGTH = 2000;
const LANGUAGES = [{ id: 'en', label: 'English' }, { id: 'ta', label: 'தமிழ்' }] as const;

interface ComposerProps {
  busy: boolean;
  onSend: (question: string) => void;
  models: ModelChoice[];
  model: string | null;
  onModel: (id: string) => void;
  placeholder?: Label;
  /** Draft mode: read a file's text into the message (PDF, DOCX, image...). */
  onAttach?: (file: File) => Promise<{ text: string; was_cut: boolean }>;
}

function ClipIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M21 12.5l-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9" />
    </svg>
  );
}

function MicIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
      <rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v4" />
    </svg>
  );
}

/** The message box: grows with the text, Enter sends, Shift+Enter adds a line. Voice uses the browser's speech service (Chrome/Edge). */
export function Composer({ busy, onSend, models, model, onModel, placeholder = LABELS.placeholder, onAttach }: ComposerProps) {
  const language = useUiLanguage();
  const [input, setInput] = useState('');
  const [note, setNote] = useState<string | null>(null);
  const [reading, setReading] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const mic = useSpeechInput();

  async function attach(picked: File) {
    if (!onAttach) return;
    setReading(true);
    setNote(null);
    try {
      const read = await onAttach(picked);
      setInput((current) => `${current.trim()}${current.trim() ? '\n' : ''}${read.text}`.slice(0, MAX_LENGTH));
      setNote(`${picked.name}: ${read.was_cut ? text(LABELS.attachCut) : text(LABELS.attached)}`);
    } catch (error) {
      setNote(error instanceof Error ? error.message : text(LABELS.failed));
    } finally {
      setReading(false);
    }
  }

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 120)}px`;
  }, [input]);

  function send(event?: FormEvent) {
    event?.preventDefault();
    if (busy || !input.trim()) return;
    mic.stop();
    onSend(input);
    setInput('');
  }

  return (
    <form onSubmit={send} className="mx-auto w-full max-w-3xl">
      <div className="flex items-end gap-2 rounded-2xl border border-[#c8c6c4] bg-white px-3 py-2 shadow-sm transition focus-within:border-[#0078d4] focus-within:shadow-md">
        {onAttach && (
          <>
            <input ref={file} type="file" className="hidden" accept=".pdf,.docx,.doc,.txt,.rtf,.odt,image/*"
              onChange={(event) => {
                const picked = event.target.files?.[0];
                event.target.value = '';
                if (picked) void attach(picked);
              }} />
            <button type="button" disabled={busy || reading} onClick={() => file.current?.click()} aria-label={text(LABELS.attach)}
              title={text(LABELS.attach)}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[#c8c6c4] text-[#605e5c] hover:bg-[#f3f2f1] disabled:opacity-40">
              <ClipIcon />
            </button>
          </>
        )}
        <label htmlFor="ask-input" className="sr-only">{text(placeholder)}</label>
        <textarea
          id="ask-input"
          ref={box}
          rows={1}
          value={input}
          maxLength={MAX_LENGTH}
          disabled={busy}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) send(event);
          }}
          placeholder={text(reading ? LABELS.reading : placeholder)}
          className="max-h-[120px] min-h-[28px] flex-1 resize-none bg-transparent py-1 text-sm text-[#201f1e] outline-none placeholder:text-[#605e5c] focus-visible:outline-none disabled:opacity-60"
        />
        {mic.supported && (
          <button
            type="button"
            disabled={busy}
            onClick={() => (mic.listening ? mic.stop() : mic.start(language === 'ta' ? 'ta-IN' : 'en-IN', setInput))}
            aria-label={text(mic.listening ? LABELS.stopSpeaking : LABELS.speak)}
            title={text(mic.listening ? LABELS.stopSpeaking : LABELS.speak)}
            className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full border transition disabled:opacity-40 ${
              mic.listening ? 'fluent-mic-live border-[#d13438] bg-[#fde7e9] text-[#d13438]' : 'border-[#c8c6c4] text-[#605e5c] hover:bg-[#f3f2f1]'}`}
          >
            <MicIcon />
          </button>
        )}
        <button
          type="submit"
          disabled={busy || !input.trim()}
          aria-label={text(LABELS.send)}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#0078d4] text-white transition hover:bg-[#106ebe] disabled:bg-[#c8c6c4]"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M12 19V5M5 12l7-7 7 7" />
          </svg>
        </button>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {models.length > 0 && <ModelPicker models={models} value={model} onChange={onModel} disabled={busy} />}
        <div className="flex h-8 items-center overflow-hidden rounded-full border border-[#c8c6c4] text-xs" role="group" aria-label="Language">
          {LANGUAGES.map((l) => (
            <button
              key={l.id}
              type="button"
              onClick={() => setUiLanguage(l.id)}
              aria-pressed={language === l.id}
              className={`px-3 py-1 ${language === l.id ? 'bg-[#deecf9] font-medium text-[#201f1e]' : 'text-[#605e5c] hover:bg-[#f3f2f1]'}`}
            >
              {l.label}
            </button>
          ))}
        </div>
        <span className="ml-auto text-[11px] text-[#a19f9d]">{text(mic.listening ? LABELS.listening : LABELS.hint)}</span>
      </div>
      {mic.error && <p className="mt-1 text-xs text-[#d13438]" role="alert">{mic.error}</p>}
      {note && <p className="mt-1 text-xs text-[#605e5c]" role="status">{note}</p>}
    </form>
  );
}
