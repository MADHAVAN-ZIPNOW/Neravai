import type { ModelState } from '../hooks/use-model-status';
import { both, LABELS } from '../labels';

interface ModelStatusBadgeProps {
  state: ModelState;
  /** True while the model is working on a message. */
  thinking: boolean;
  detail: string;
  onRefresh: () => void;
}

const STYLES = {
  ready: 'bg-emerald-100 text-emerald-900',
  checking: 'bg-slate-200 text-slate-800',
  thinking: 'bg-violet-100 text-violet-900',
  bad: 'bg-rose-100 text-rose-900',
};

export function ModelStatusBadge({ state, thinking, detail, onRefresh }: ModelStatusBadgeProps) {
  const view = thinking
    ? { style: STYLES.thinking, text: both(LABELS.modelThinking) }
    : state === 'ready'
      ? { style: STYLES.ready, text: both(LABELS.modelReady) }
      : state === 'checking'
        ? { style: STYLES.checking, text: both(LABELS.modelChecking) }
        : state === 'model-missing'
          ? { style: STYLES.bad, text: both(LABELS.modelMissing) }
          : { style: STYLES.bad, text: both(LABELS.modelOffline) };
  return (
    <button
      type="button"
      onClick={onRefresh}
      title={detail || view.text}
      aria-label={`Model status: ${view.text}. Click to check again.`}
      className={`inline-flex min-h-11 max-w-full items-center gap-2 truncate rounded-full px-3 text-xs font-semibold ${view.style}`}
    >
      <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full bg-current ${thinking ? 'animate-pulse' : ''}`} />
      <span className="truncate">{view.text}</span>
    </button>
  );
}
