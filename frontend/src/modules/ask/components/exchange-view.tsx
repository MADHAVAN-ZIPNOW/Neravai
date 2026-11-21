import { useState } from 'react';
import { TextPager } from '../../../ui/text-pager';
import { LABELS, text } from '../labels';
import type { Exchange } from '../types';
import { MsBadge } from '../../../ui/ms-logo';
import { SourcesPanel } from './sources-panel';
import { Thinking } from './thinking';

function Badge({ label, tone }: { label: string; tone: string }) {
  return <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${tone}`}>{label}</span>;
}

function CopyButton({ value }: { value: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setDone(true);
          window.setTimeout(() => setDone(false), 1500);
        } catch {
          /* the clipboard may be blocked */
        }
      }}
      className="rounded-md px-2 py-1 text-xs text-[#605e5c] hover:bg-[#f3f2f1]"
    >
      {text(done ? LABELS.copied : LABELS.copy)}
    </button>
  );
}

/** One question and its answer: the question on the right, the checked answer on the left, its sources beside it. Paged, never scrolled. */
export function ExchangeView({ exchange, onRetry }: { exchange: Exchange; onRetry: () => void }) {
  const { answer, error } = exchange;
  let body;
  if (error) {
    body = (
      <div className="rounded-lg border border-[#f1bbbc] bg-[#fde7e9] p-3 text-sm text-[#a4262c]">
        {error === 'not_enabled' ? text(LABELS.notEnabled) : `${text(LABELS.failed)}: ${error}`}
        <button type="button" onClick={onRetry} className="ml-3 font-semibold underline">{text(LABELS.retry)}</button>
      </div>
    );
  } else if (!answer) {
    body = <Thinking />;
  } else if (answer.answer) {
    body = (
      <div className="flex h-full min-h-0 flex-col">
        <div className="mb-2 flex flex-wrap gap-1.5">
          {answer.status === 'conflicting' && <Badge label={text(LABELS.conflicting)} tone="bg-[#fff4ce] text-[#835b00]" />}
          {answer.partial && <Badge label={text(LABELS.partial)} tone="bg-[#fff4ce] text-[#835b00]" />}
          {answer.confidence && <Badge label={`${text(LABELS.confidence)}: ${answer.confidence}`} tone="bg-[#f3f2f1] text-[#323130]" />}
          {answer.model && <Badge label={answer.model.model} tone="bg-[#eff6fc] text-[#004578]" />}
        </div>
        <div className="min-h-0 flex-1 text-[#201f1e]"><TextPager text={answer.answer} /></div>
        <div className="mt-2 flex items-center gap-1 border-t border-[#edebe9] pt-1.5">
          <CopyButton value={answer.answer} />
          <span className="ml-auto text-[11px] text-[#a19f9d]">{text(LABELS.checkNote)}</span>
        </div>
      </div>
    );
  } else {
    body = (
      <div className="rounded-lg border border-[#ffe8a3] bg-[#fff4ce] p-3 text-sm text-[#323130]">
        <p className="font-semibold">{text(LABELS.noAnswer)}: {answer.refusal?.reason}</p>
        <ul className="mt-1 list-disc pl-5 text-[#605e5c]">
          {(answer.refusal?.next_steps ?? []).map((step) => <li key={step}>{step}</li>)}
        </ul>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-4">
      <div className="flex shrink-0 justify-end">
        <p className="line-clamp-3 max-w-[85%] rounded-2xl rounded-br-md bg-[#deecf9] px-4 py-2.5 text-sm text-[#201f1e]">{exchange.question}</p>
      </div>
      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[3fr_2fr]">
        <div className="flex min-h-0 gap-3">
          <MsBadge size={32} />
          <div className="min-h-0 min-w-0 flex-1">{body}</div>
        </div>
        {answer && <SourcesPanel key={answer.trace_id} citations={answer.citations} />}
      </div>
    </div>
  );
}
