import { useState } from 'react';
import { text } from '../../ask/labels';
import { LABELS as ASK } from '../../ask/labels';
import type { RagAnswer, RagCitation } from '../../ask/types';
import { RichText } from '../../../ui/rich-text';
import { CHAT } from '../chat-labels';

function Badge({ label, tone }: { label: string; tone: string }) {
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${tone}`}>{label}</span>;
}

/** How a source was found. kg = the knowledge graph found or confirmed it (drawn with a yellow line); an older answer without `found_by` counts as RAG. */
type Origin = 'rag' | 'kg' | 'both';
function originOf(citation: RagCitation): Origin {
  const found = citation.found_by ?? [];
  const graph = found.includes('kg');
  const search = found.length === 0 || found.some((method) => method !== 'kg');
  return graph ? (search ? 'both' : 'kg') : 'rag';
}
const usesGraph = (citation: RagCitation) => originOf(citation) !== 'rag';
const originLabel = (origin: Origin) => text(origin === 'kg' ? CHAT.originKg : origin === 'both' ? CHAT.originBoth : CHAT.originRag);

/** The [n] source numbers Claude keeps at the end of each statement (one or several, "[1]", "[1][2]" or "[1], [2]"). The screen uses them, then hides them. */
const MARKERS = /\s*\[\d+\](?:\s*,?\s*\[\d+\])*/g;
const stripMarkers = (line: string) => line.replace(MARKERS, '').replace(/\s+$/, '');

/** The answer with a yellow line beside every statement that rests on a source the knowledge graph found or confirmed. Consecutive lines of the same kind
 *  stay together (a bullet list stays one list); lines with no source number (an introduction, a heading) get no line. */
function AnswerLines({ answer, graphMarkers }: { answer: string; graphMarkers: Set<number> }) {
  const groups: { graph: boolean; lines: string[] }[] = [];
  for (const raw of answer.replace(/\r/g, '').split('\n')) {
    const markers = [...raw.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1]));
    const line = stripMarkers(raw);
    const last = groups[groups.length - 1];
    if (!line.trim()) {
      if (last) last.lines.push('');
      continue;
    }
    const graph = markers.some((n) => graphMarkers.has(n));
    if (last && last.graph === graph) last.lines.push(line);
    else groups.push({ graph, lines: [line] });
  }
  return (
    <>
      {groups.map((group, index) => (
        <div key={index} className={group.graph ? 'my-1 border-l-4 border-l-[#f2c500] bg-[#fffbe6] py-0.5 pl-3' : 'my-1'}>
          <RichText text={group.lines.join('\n').trim()} />
        </div>
      ))}
    </>
  );
}

/** A document answer inside the conversation: the checked text, numbered source chips, and each source's exact quote on demand.
 *  Sources the knowledge graph found or confirmed carry a yellow line and a KG tag, so RAG-only and graph-supported evidence can be told apart. */
export function AnswerCard({ answer, error, onFollowUp, followUpDisabled = false, documentNames = {} }:
  { answer: RagAnswer | null; error: string | null; onFollowUp?: (question: string) => void; followUpDisabled?: boolean; documentNames?: Record<number, string> }) {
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
  const graphCitations = answer.citations.filter(usesGraph);
  const anyGraph = graphCitations.length > 0;
  const graphMarkers = new Set(graphCitations.map((c) => c.marker));
  const hasMarkers = /\[\d+\]/.test(answer.answer);
  const cached = answer.from_cache === true; // served from the server's cache: drawn in light red so it can be told apart from a fresh answer
  return (
    <div
      title={cached ? 'Served from cache' : undefined}
      className={`rounded-xl border shadow-[0_1px_2px_rgba(0,0,0,0.06)] ${cached ? 'border-[#f1bbbc] bg-[#fde7e9]' : 'border-[#e1dfdd] bg-white'}`}
    >
      <div className="flex flex-wrap items-center gap-1.5 border-b border-[#f3f2f1] px-4 py-2">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-[#605e5c]">📚 {text(CHAT.fromDocs)}</span>
        {anyGraph && <Badge label={`🟡 ${text(CHAT.kgUsed)}`} tone="bg-[#fff4ce] text-[#835b00]" />}
        {answer.status === 'conflicting' && <Badge label={text(ASK.conflicting)} tone="bg-[#fff4ce] text-[#835b00]" />}
        {answer.partial && <Badge label={text(ASK.partial)} tone="bg-[#fff4ce] text-[#835b00]" />}
        {answer.confidence && <Badge label={`${text(ASK.confidence)}: ${answer.confidence}`} tone="bg-[#f3f2f1] text-[#323130]" />}
      </div>
      <div className="px-4 py-3">
        {hasMarkers && anyGraph ? <AnswerLines answer={answer.answer} graphMarkers={graphMarkers} /> : <RichText text={hasMarkers ? answer.answer.split('\n').map(stripMarkers).join('\n') : answer.answer} />}
      </div>
      {answer.opinion && (
        <p className="mx-4 mb-3 rounded-md border border-[#ffe8a3] bg-[#fffbeb] px-3 py-1.5 text-xs text-[#835b00]">{text(CHAT.opinion)}</p>
      )}
      {answer.citations.length > 0 && (
        <div className="border-t border-[#f3f2f1] px-4 py-2.5">
          <div className="flex flex-wrap gap-1.5">
            {answer.citations.map((c) => {
              const origin = originOf(c);
              const graph = origin !== 'rag';
              const active = open === c.marker;
              return (
                <button
                  key={c.marker}
                  type="button"
                  onClick={() => setOpen(active ? null : c.marker)}
                  aria-expanded={active}
                  className={`flex items-center gap-1.5 rounded-full border border-l-4 px-2.5 py-1 text-xs transition ${
                    graph ? 'border-[#e8d27a] border-l-[#f2c500] bg-[#fffbe6] text-[#323130] hover:bg-[#fff4ce]'
                      : active ? 'border-[#0078d4] bg-[#eff6fc] text-[#004578]' : 'border-[#e1dfdd] text-[#323130] hover:bg-[#f3f2f1]'}`}
                >
                  <span className={`rounded px-1 text-[10px] font-bold ${graph ? 'bg-[#f2c500] text-[#323130]' : 'bg-[#e1dfdd] text-[#605e5c]'}`}>{originLabel(origin)}</span>
                  {documentNames[c.document_id] ? `📄 ${documentNames[c.document_id]}` : `${text(ASK.document)} ${c.document_id}`} · p.{c.page_start}{c.section ? ` · ${c.section}` : ''}
                </button>
              );
            })}
          </div>
          {anyGraph && <p className="mt-2 text-[11px] text-[#605e5c]">{text(CHAT.kgLegend)}</p>}
          {shown && shown.quotes.map((quote) => (
            <blockquote
              key={quote}
              className={`mt-2 rounded-r-md border-l-4 px-3 py-2 text-sm leading-6 text-[#201f1e] ${
                usesGraph(shown) ? 'border-[#f2c500] bg-[#fffbe6]' : 'border-[#107c10] bg-[#f3faf3]'}`}
            >
              “{quote}”
            </blockquote>
          ))}
        </div>
      )}
      {onFollowUp && (answer.follow_up_questions ?? []).length > 0 && (
        <div className="border-t border-[#f3f2f1] px-4 py-2.5">
          <div className="flex flex-wrap gap-1.5">
            {(answer.follow_up_questions ?? []).map((question) => (
              <button key={question} type="button" disabled={followUpDisabled} onClick={() => onFollowUp(question)}
                className="rounded-full border border-[#e1dfdd] px-3 py-1 text-left text-xs text-[#0f6cbd] transition hover:bg-[#eff6fc] disabled:cursor-not-allowed disabled:opacity-50">
                {question}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
