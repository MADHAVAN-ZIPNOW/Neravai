import { useState, type KeyboardEvent } from 'react';
import { Button } from '../../../ui/button';
import { useSpeechInput, type SpeechLanguage } from '../hooks/use-speech-input';
import { both, LABELS } from '../labels';

const MAX_LENGTH = 8000;

interface MessageInputProps {
  disabled: boolean;
  onSend: (text: string) => void;
}

/** Enter sends, Shift+Enter adds a line. Tamil and English are typed the same way. The mic dictates into the box. */
export function MessageInput({ disabled, onSend }: MessageInputProps) {
  const [text, setText] = useState('');
  const [language, setLanguage] = useState<SpeechLanguage>('ta-IN');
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

  return (
    <div className="shrink-0 border-t border-slate-200 pt-3">
      <div className="flex items-end gap-2">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          maxLength={MAX_LENGTH}
          rows={2}
          lang="ta"
          aria-label={LABELS.placeholder.en}
          placeholder={`${LABELS.placeholder.en}\n${LABELS.placeholder.ta}`}
          className="h-20 min-w-0 flex-1 resize-none rounded-md border border-slate-300 px-3 py-2 text-sm leading-6 focus:border-blue-700"
        />
        {speech.supported && (
          <div className="flex h-20 shrink-0 flex-col justify-between">
            <select
              value={language}
              onChange={(event) => setLanguage(event.target.value as SpeechLanguage)}
              disabled={speech.listening}
              aria-label="Voice language"
              className="min-h-11 rounded-md border border-slate-300 bg-white px-1 text-sm"
            >
              <option value="ta-IN">தமிழ்</option>
              <option value="en-IN">English</option>
            </select>
          </div>
        )}
        {speech.supported && (
          <Button
            variant={speech.listening ? 'danger' : 'secondary'}
            onClick={toggleMic}
            disabled={disabled}
            className="h-20 shrink-0 px-3"
            aria-label={speech.listening ? 'Stop voice input' : 'Start voice input'}
            aria-pressed={speech.listening}
            title="Voice uses your browser's speech service: the audio leaves this PC. Use test data only."
          >
            {speech.listening ? '■ Stop' : '🎤 Voice'}
          </Button>
        )}
        <Button onClick={submit} disabled={!canSend} className="h-20 shrink-0" aria-label={LABELS.send.en}>
          {both(LABELS.send)}
        </Button>
      </div>
      {speech.supported && speech.listening && (
        <p className="pt-1 text-xs text-amber-800">
          Listening… Voice is processed by your browser&apos;s speech service (Google or Microsoft): the audio leaves this PC.
        </p>
      )}
      {speech.error && <p className="pt-1 text-xs text-rose-800">{speech.error}</p>}
      {!speech.supported && <p className="pt-1 text-xs text-slate-500">Voice input needs Chrome or Edge.</p>}
    </div>
  );
}
