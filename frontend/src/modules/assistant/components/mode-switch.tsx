import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';

export type ChatMode = 'draft' | 'ask';

const MODES: { id: ChatMode; icon: string; label: typeof CHAT.draft }[] = [
  { id: 'draft', icon: '✍️', label: CHAT.draft },
  { id: 'ask', icon: '🔎', label: CHAT.ask },
];

/** Fluent segmented control: what this chat does (draft a petition, or answer from the documents). */
export function ModeSwitch({ mode, onChange, disabled }: { mode: ChatMode; onChange: (mode: ChatMode) => void; disabled?: boolean }) {
  return (
    <div role="tablist" aria-label="Chat mode" className="flex h-8 items-center rounded-full border border-[#c8c6c4] bg-white p-0.5 text-xs">
      {MODES.map((m) => (
        <button
          key={m.id}
          type="button"
          role="tab"
          aria-selected={mode === m.id}
          disabled={disabled}
          onClick={() => onChange(m.id)}
          className={`flex h-full items-center gap-1.5 rounded-full px-3 font-medium transition disabled:opacity-50 ${
            mode === m.id ? 'bg-[#0078d4] text-white shadow-sm' : 'text-[#323130] hover:bg-[#f3f2f1]'}`}
        >
          <span aria-hidden>{m.icon}</span>
          {text(m.label)}
        </button>
      ))}
    </div>
  );
}
