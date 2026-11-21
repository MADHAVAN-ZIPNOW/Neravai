import { LABELS, SUGGESTIONS, text, type Label } from '../labels';
import { MsBadge } from '../../../ui/ms-logo';

/** The start screen: greeting and four example questions (one click asks it). `m-auto` centres it when there is room and pins it to the
 * top when there is not, so it is never cut off at the top. */
type Suggestion = (typeof SUGGESTIONS)[number];

interface EmptyStateProps {
  name: string;
  disabled: boolean;
  onAsk: (question: string) => void;
  intro?: Label;
  suggestions?: Suggestion[];
}

export function EmptyState({ name, disabled, onAsk, intro = LABELS.intro, suggestions = SUGGESTIONS }: EmptyStateProps) {
  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="m-auto w-full max-w-4xl text-center">
        <span className="mx-auto flex justify-center"><MsBadge size={52} /></span>
        <h2 className="mt-3 text-2xl font-semibold text-[#201f1e]">{text(LABELS.hello)}, {name}</h2>
        <p className="mx-auto mt-1 max-w-2xl text-sm text-[#605e5c]">{text(intro)}</p>
        <div className="mt-5 grid gap-3 text-left sm:grid-cols-2 xl:grid-cols-4">
          {suggestions.map((s) => (
            <button
              key={s.title.en}
              type="button"
              disabled={disabled}
              onClick={() => onAsk(text(s.text))}
              className="flex flex-col rounded-xl border border-[#e1dfdd] bg-white p-3 text-left shadow-sm transition hover:border-[#0078d4] hover:shadow-md disabled:opacity-40"
            >
              <span className="flex items-center gap-2">
                <span className="text-base" aria-hidden>{s.icon}</span>
                <span className="text-sm font-semibold text-[#201f1e]">{text(s.title)}</span>
              </span>
              <span className="mt-1 line-clamp-2 text-xs leading-5 text-[#605e5c]">{text(s.text)}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
