import { WordMark } from '../../../ui/file-actions';
import type { GeneratedPetition } from '../types';

const DAY = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const CLOCK = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' });

/** "tn_divorce_contested_13_1_ia_tamil" -> "Divorce contested 13(1)(ia)"; "tn_bail_english_2" -> "Bail · variant 2". */
export function templateLabel(name: string): string {
  let text = name.replace(/^tn_/, '').replace(/_(tamil|english|mixed)(?=_\d+$|$)/, '');
  const variant = /_(\d+)$/.exec(text);
  text = text.replace(/_(\d+)$/, '').replace(/(\d+)_(\d+)_([a-z]+)/g, '$1($2)($3)').replace(/_/g, ' ');
  text = text.charAt(0).toUpperCase() + text.slice(1);
  return variant ? `${text} · variant ${variant[1]}` : text;
}

/** The petition as a document: Word icon and a fixed-width reference (PET-0009). */
export function PetitionRef({ id }: { id: string }) {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <WordMark />
      <span className="font-semibold tabular-nums text-[#242424]">PET-{String(id).padStart(4, '0')}</span>
    </span>
  );
}

export function Parties({ row }: { row: GeneratedPetition }) {
  const missing = <span className="font-normal italic text-[#a19f9d]">Not given</span>;
  return (
    <span className="font-semibold text-[#242424]">
      {row.petitioner_name ?? missing} <span className="font-normal text-[#8a8886]">vs</span> {row.respondent_name ?? missing}
    </span>
  );
}

export function TemplateName({ row }: { row: GeneratedPetition }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5" title={row.template_name}>
      <span>{row.variant_label || templateLabel(row.template_name)}</span>
      <span className="rounded bg-[#f3f2f1] px-1.5 text-[11px] font-semibold text-[#616161]">v{row.template_version}</span>
    </span>
  );
}

export function Created({ iso }: { iso: string }) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return <span>—</span>;
  return (
    <span className="flex flex-col whitespace-nowrap leading-5">
      <span className="text-[#242424]">{DAY.format(date)}</span>
      <span className="text-xs text-[#8a8886]">{CLOCK.format(date)}</span>
    </span>
  );
}
