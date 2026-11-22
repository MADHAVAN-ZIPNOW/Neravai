import { useState } from 'react';
import { getUiLanguage } from '../../../hooks/ui-language';
import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';
import type { CaseView } from '../types';
import { TemplatePicker } from './template-picker';

interface CaseCardProps {
  view: CaseView;
  busy: boolean;
  onPickTemplate: (id: number) => void;
  onChangeTemplate: () => void;
  onEdit: () => void;
  onGenerate: () => void;
  onDownload: (kind: 'docx' | 'pdf') => void;
  onClear: () => void;
  onAdvanced: () => void;
}

const pretty = (value: string | null) => (value ? value.replace(/_/g, ' ') : null);

function Action({ label, onClick, disabled, tone = 'plain' }: { label: string; onClick: () => void; disabled: boolean; tone?: 'plain' | 'primary' | 'danger' }) {
  const tones = { plain: 'border border-[#c8c6c4] bg-white text-[#323130] hover:bg-[#f3f2f1]', primary: 'bg-[#0078d4] text-white hover:bg-[#106ebe]',
    danger: 'border border-[#c8c6c4] bg-white text-[#a4262c] hover:bg-[#fde7e9]' };
  return (
    <button type="button" onClick={onClick} disabled={disabled} className={`rounded-md px-3 py-1.5 text-xs font-semibold transition disabled:opacity-50 ${tones[tone]}`}>
      {label}
    </button>
  );
}

/** The petition being drafted, pinned above the conversation: what it is, how complete it is, and every action on it. */
const MISSING_SHOWN = 12;

export function CaseCard({ view, busy, onPickTemplate, onChangeTemplate, onEdit, onGenerate, onDownload, onClear, onAdvanced }: CaseCardProps) {
  const [open, setOpen] = useState(view.template === null);
  const [allMissing, setAllMissing] = useState(false);
  const required = view.fields.filter((f) => f.required);
  const done = required.filter((f) => !f.missing).length;
  const percent = required.length ? Math.round((done / required.length) * 100) : 0;
  const missing = view.fields.filter((f) => f.missing);
  const tamil = getUiLanguage() === 'ta';
  const chips = [pretty(view.jurisdiction), view.language, view.template ? `${view.template.template_name} · v${view.template.version}` : null]
    .filter((c): c is string => Boolean(c));

  return (
    <section aria-label={text(CHAT.caseTitle)} className="mx-auto w-full max-w-3xl rounded-xl border border-[#e1dfdd] bg-[#faf9f8] shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#deecf9] text-lg" aria-hidden>📄</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold capitalize text-[#201f1e]">{pretty(view.petition_type) ?? text(CHAT.newPetition)}</p>
          <div className="mt-0.5 flex flex-wrap gap-1">
            {chips.map((c) => <span key={c} className="truncate rounded bg-white px-1.5 py-0.5 text-[11px] text-[#605e5c] ring-1 ring-[#e1dfdd]">{c}</span>)}
          </div>
        </div>
        {required.length > 0 && (
          <div className="w-36" title={`${done} / ${required.length}`}>
            <div className="flex justify-between text-[11px] text-[#605e5c]"><span>{text(CHAT.details)}</span><span>{done}/{required.length}</span></div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[#edebe9]">
              <div className={`h-full rounded-full ${percent === 100 ? 'bg-[#107c10]' : 'bg-[#0078d4]'}`} style={{ width: `${percent}%` }} />
            </div>
          </div>
        )}
        <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
          className="rounded-md px-2 py-1 text-xs font-semibold text-[#0078d4] hover:bg-[#eff6fc]">
          {open ? text(CHAT.hide) : text(CHAT.show)} {open ? '▴' : '▾'}
        </button>
      </div>

      {open && (
        <div className="border-t border-[#edebe9] px-4 py-3">
          {view.template === null ? (
            <div className="h-56">
              <TemplatePicker options={view.template_options} disabled={busy} onPick={onPickTemplate} />
            </div>
          ) : (
            <>
              {view.date_problems.length > 0 && <p role="alert" className="mb-2 rounded-md bg-[#fff4ce] px-2 py-1 text-xs text-[#835b00]">{view.date_problems.join('; ')}</p>}
              {missing.length > 0 ? (
                <>
                  <p className="text-xs font-semibold text-[#323130]">{text(CHAT.stillNeeded)} ({missing.length})</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {(allMissing ? missing : missing.slice(0, MISSING_SHOWN)).map((f) => (
                      <span key={f.key} className="rounded-full border border-[#f1bbbc] bg-white px-2 py-0.5 text-[11px] text-[#a4262c]">{tamil ? f.label_ta : f.label_en}</span>
                    ))}
                    {missing.length > MISSING_SHOWN && (
                      <button type="button" onClick={() => setAllMissing(!allMissing)}
                        className="rounded-full border border-[#c7e0f4] bg-[#eff6fc] px-2 py-0.5 text-[11px] font-semibold text-[#0f6cbd] hover:bg-[#deecf9]">
                        {allMissing ? text(CHAT.hide) : `+${missing.length - MISSING_SHOWN}`}
                      </button>
                    )}
                  </div>
                </>
              ) : (
                <p className="text-xs font-semibold text-[#107c10]">✓ {text(CHAT.ready)}</p>
              )}
            </>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {view.can_generate && <Action label={text(CHAT.generate)} onClick={onGenerate} disabled={busy} tone="primary" />}
            {view.latest_document_id && <Action label="DOCX" onClick={() => onDownload('docx')} disabled={busy} />}
            {view.latest_document_id && <Action label="PDF" onClick={() => onDownload('pdf')} disabled={busy} />}
            <Action label={text(CHAT.editCase)} onClick={onEdit} disabled={busy} />
            {view.template && <Action label={text(CHAT.changeTemplate)} onClick={onChangeTemplate} disabled={busy} />}
            <Action label={text(CHAT.advanced)} onClick={onAdvanced} disabled={busy} />
            <span className="flex-1" />
            <Action label={text(CHAT.clearChat)} onClick={onClear} disabled={busy} tone="danger" />
          </div>
        </div>
      )}
    </section>
  );
}
