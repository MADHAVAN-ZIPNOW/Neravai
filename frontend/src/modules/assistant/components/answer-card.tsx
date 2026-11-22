import { useState } from 'react';
import { text } from '../../ask/labels';
import { LABELS as ASK } from '../../ask/labels';
import type { RagAnswer } from '../../ask/types';
import { RichText } from '../../../ui/rich-text';
import { CHAT } from '../chat-labels';

function Badge({ label, tone }: { label: string; tone: string }) {
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${tone}`}>{label}</span>;
}

/** A document answer inside the conversation: the checked text, numbered source chips, and each source's exact quote on demand. */
export function AnswerCard({ answer, error }: { answer: RagAnswer | null; error: string | null }) {
  const [open, setOpen] = useState<number | null>(null);
  if (error) {
    return (
      <div className="rounded-xl border border-[#f1bbbc] bg-[#fde7e9] px-4 py-3 text-sm text-[#a4262c]">
        {error === 'not_enabled' ? text(ASK.notEnabled) : `${text(ASK.failed)}: ${error}`}
      </div>
    );
  }
  if (!answer) return null;
  if (!answer.answer) {
    return (
      <div className="rounded-xl border border-[#ffe8a3] bg-[#fffbeb] px-4 py-3 text-sm text-[#323130]">
        <p className="font-semibold">{answer.refusal?.reason}</p>
        {(answer.refusal?.next_steps ?? []).length > 0 && (
          <ul className="mt-1 list-disc pl-5 text-[#605e5c]">{answer.refusal?.next_steps.map((s) => <li key={s}>{s}</li>)}</ul>
        )}
      </div>
    );
  }
  const shown = answer.citations.find((c) => c.marker === open) ?? null;
  return (
    <div className="rounded-xl border border-[#e1dfdd] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-[#f3f2f1] px-4 py-2">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-[#605e5c]">📚 {text(CHAT.fromDocs)}</span>
        {answer.status === 'conflicting' && <Badge label={text(ASK.conflicting)} tone="bg-[#fff4ce] text-[#835b00]" />}
        {answer.partial && <Badge label={text(ASK.partial)} tone="bg-[#fff4ce] text-[#835b00]" />}
        {answer.confidence && <Badge label={`${text(ASK.confidence)}: ${answer.confidence}`} tone="bg-[#f3f2f1] text-[#323130]" />}
      </div>
      <div className="px-4 py-3"><RichText text={answer.answer} /></div>
      {answer.opinion && (
        <p className="mx-4 mb-3 rounded-md border border-[#ffe8a3] bg-[#fffbeb] px-3 py-1.5 text-xs text-[#835b00]">{text(CHAT.opinion)}</p>
      )}
      {answer.citations.length > 0 && (
        <div className="border-t border-[#f3f2f1] px-4 py-2.5">
          <div className="flex flex-wrap gap-1.5">
            {answer.citations.map((c) => (
              <button
                key={c.marker}
                type="button"
                onClick={() => setOpen(open === c.marker ? null : c.marker)}
                aria-expanded={open === c.marker}
                className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition ${
                  open === c.marker ? 'border-[#0078d4] bg-[#eff6fc] text-[#004578]' : 'border-[#e1dfdd] text-[#323130] hover:bg-[#f3f2f1]'}`}
              >
                {text(ASK.document)} {c.document_id} · p.{c.page_start}{c.section ? ` · ${c.section}` : ''}
              </button>
            ))}
          </div>
          {shown && shown.quotes.map((quote) => (
            <blockquote key={quote} className="mt-2 rounded-r-md border-l-4 border-[#107c10] bg-[#f3faf3] px-3 py-2 text-sm leading-6 text-[#201f1e]">
              “{quote}”
            </blockquote>
          ))}
        </div>
      )}
    </div>
  );
}
