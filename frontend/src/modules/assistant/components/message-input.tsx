import { useRef, useState, type KeyboardEvent } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { useUiLanguage } from '../../../hooks/ui-language';
import { useSpeechInput, type SpeechLanguage } from '../hooks/use-speech-input';
import { LABELS, text as label } from '../labels';
import { AttachIcon } from './attach-icon';
import { MicIcon } from './mic-icon';
import { RocketIcon } from './rocket-icon';

const MAX_LENGTH = 8000;
const ACCEPT = '.pdf,.docx,.doc,.txt,.png,.jpg,.jpeg';
const RAINBOW = 'linear-gradient(90deg,#38bdf8,#818cf8,#ec4899,#f59e0b,#84cc16,#22c55e)';

interface MessageInputProps {
  disabled: boolean;
  onSend: (text: string) => void;
  /** Reads the text of an attached file; it is placed in the box for the user to check before sending. */
  onAttach: (file: File) => Promise<{ text: string; was_cut: boolean }>;
}

/** Enter sends, Shift+Enter adds a line. The paperclip reads a file into the box; the mic dictates into it. */
export function MessageInput({ disabled, onSend, onAttach }: MessageInputProps) {
  const [text, setText] = useState('');
  const language: SpeechLanguage = useUiLanguage() === 'ta' ? 'ta-IN' : 'en-IN'; // voice follows the top-bar language
  const [reading, setReading] = useState(false);
  const [attachNote, setAttachNote] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const speech = useSpeechInput();
  const canSend = !disabled && text.trim().length > 0;

  const submit = () => {
    if (!canSend) return;
    speech.stop();
    onSend(text.trim());
    setText('');
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  const toggleMic = () => {
    if (speech.listening) {
      speech.stop();
      return;
    }
    const before = text.trim();
    speech.start(language, (heard) => setText(`${before}${before && heard ? ' ' : ''}${heard}`.slice(0, MAX_LENGTH)));
  };

  const pickFile = async (file: File) => {
    setReading(true);
    setAttachNote(null);
    try {
      const result = await onAttach(file);
      setText((current) => `${current.trim()}${current.trim() ? '\n' : ''}${result.text}`.slice(0, MAX_LENGTH));
      setAttachNote(result.was_cut ? `${file.name}: only the first ${MAX_LENGTH} characters were added.` : `${file.name} was added to the message.`);
    } catch (caught) {
      setAttachNote(errorMessage(caught));
    } finally {
      setReading(false);
    }
  };

  const heard = text.trim();
  return (
    <div className="shrink-0 pt-3">
      {speech.listening && (
        <div className="livecap" aria-live="polite">
          <span className="wave" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
          </span>
          <span className={`min-w-0 break-words ${heard ? '' : 'idle'}`}>{heard ? heard.slice(-160) : 'Listening… start speaking'}</span>
        </div>
      )}
      <div className="rounded-[2rem] p-0.5" style={{ background: RAINBOW }}>
        <div className="flex items-center gap-2 rounded-[1.9rem] bg-slate-50 p-2">
          <input
            ref={fileRef}
            type="file"
            hidden
            tabIndex={-1}
            accept={ACCEPT}
            aria-label="Choose a file to read"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              if (file) void pickFile(file);
            }}
          />
          <button
            type="button"
            className="attach-orb"
            onClick={() => fileRef.current?.click()}
            disabled={disabled || reading}
            aria-label="Attach a file"
            title="Attach a PDF, Word, text or image file: its text is added to the message"
          >
            <AttachIcon />
          </button>
          <textarea
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={onKeyDown}
            maxLength={MAX_LENGTH}
            rows={1}
            lang="ta"
            aria-label={label(LABELS.placeholder)}
            placeholder={label(LABELS.placeholder)}
            style={{ outline: 'none', boxShadow: 'none' }}
            className="max-h-28 min-h-12 min-w-0 flex-1 resize-none border-0 bg-transparent px-2 py-3 text-base leading-6 text-slate-900 placeholder:text-slate-500"
          />
          {speech.supported && (
            <button
              type="button"
              onClick={toggleMic}
              disabled={disabled}
              aria-label={speech.listening ? 'Stop voice input' : 'Start voice input'}
              aria-pressed={speech.listening}
              title="Voice uses your browser's speech service: the audio leaves this PC. Use test data only."
              className={`attach-orb mic-orb${speech.listening ? ' on' : ''}`}
            >
              {speech.listening ? <span aria-hidden="true" className="h-4 w-4 rounded-sm bg-white" /> : <MicIcon />}
            </button>
          )}
          <button
            type="button"
            onClick={submit}
            disabled={!canSend}
            aria-label={label(LABELS.send)}
            title={label(LABELS.send)}
            className={`rocket-send${canSend ? ' ready' : ''}`}
          >
            <RocketIcon />
          </button>
        </div>
      </div>
      {reading && <p className="pt-1 text-xs text-slate-600">Reading the file…</p>}
      {attachNote && !reading && <p className="pt-1 text-xs text-slate-700">{attachNote}</p>}
      {speech.listening && (
        <p className="pt-1 text-xs text-amber-800">
          Listening… Voice is processed by your browser&apos;s speech service (Google or Microsoft): the audio leaves this PC.
        </p>
      )}
      {speech.error && <p className="pt-1 text-xs text-rose-800">{speech.error}</p>}
      {!speech.supported && <p className="pt-1 text-xs text-slate-500">Voice input needs Chrome or Edge.</p>}
    </div>
  );
}
