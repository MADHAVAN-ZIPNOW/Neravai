import { useState, type KeyboardEvent } from 'react';
import { Button } from '../../../ui/button';
import { both, LABELS } from '../labels';

const MAX_LENGTH = 8000;

interface MessageInputProps {
  disabled: boolean;
  onSend: (text: string) => void;
}

/** Enter sends, Shift+Enter adds a line. Tamil and English are typed the same way. */
export function MessageInput({ disabled, onSend }: MessageInputProps) {
  const [text, setText] = useState('');
  const canSend = !disabled && text.trim().length > 0;

  const submit = () => {
    if (!canSend) return;
    onSend(text.trim());
    setText('');
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className="flex shrink-0 items-end gap-2 border-t border-slate-200 pt-3">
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
      <Button onClick={submit} disabled={!canSend} className="h-20 shrink-0" aria-label={LABELS.send.en}>
        {both(LABELS.send)}
      </Button>
    </div>
  );
}
