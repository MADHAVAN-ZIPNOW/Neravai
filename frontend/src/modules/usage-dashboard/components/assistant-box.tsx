import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';

/** A quick message box: sends you to the chat. */
export function AssistantBox() {
  const [text, setText] = useState('');
  const go = useNavigate();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    go('/assistant', { state: { question: text.trim() } });
  };
  return (
    <div className="rounded-lg border border-[#e1dfdd] bg-white p-3 shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className="text-3xl">⚖️</span>
        <div>
          <p className="text-sm font-semibold text-[#242424]">Lawyer AI</p>
          <p className="text-xs text-[#605e5c]">Your legal assistant is ready</p>
        </div>
      </div>
      <form onSubmit={submit} className="mt-2 flex gap-2">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a message…" aria-label="Message"
          className="min-h-9 min-w-0 flex-1 rounded border border-[#d1d1d1] px-3 text-sm outline-none focus:border-[#0f6cbd]" />
        <button type="submit" aria-label="Send" className="flex h-9 w-9 items-center justify-center rounded bg-[#0f6cbd] text-white hover:bg-[#0c5a9e]">➤</button>
      </form>
    </div>
  );
}
