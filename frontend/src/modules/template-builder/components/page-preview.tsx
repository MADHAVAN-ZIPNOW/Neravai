import { Fragment, useEffect, useMemo, useState } from 'react';
import { usePaging } from '../../../hooks/use-paging';
import { formatLabel } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { PagerBar } from '../../../ui/pager';
import { EmptyView } from '../../../ui/view-states';
import { paginateSections, type PreviewBlock } from '../lib/paginate-template';
import type { BuildField, BuildSection } from '../types';

const VARIABLE = /(\{\{[^}]+\}\})/g;
const A4_WIDTH = 210;
const A4_HEIGHT = 297;
const TEXT_LINES_ACROSS_SHEET = 52; // font size = sheet height / 52, so the text scales with the sheet

type Labels = Map<string, string>;

function variableName(part: string): string {
  return part.slice(2, -2).trim();
}

function labelOf(name: string, labels: Labels): string {
  return labels.get(name) ?? formatLabel(name);
}

/** Text with every {{variable}} highlighted; hovering shows the field's label. */
function MarkedText({ text, labels }: { text: string; labels: Labels }) {
  return (
    <>
      {text.split(VARIABLE).map((part, index) =>
        part.startsWith('{{') ? (
          <mark key={index} title={labelOf(variableName(part), labels)} className="rounded bg-amber-200 px-[0.2em] text-amber-950">
            {part}
          </mark>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  );
}

function BlockView({ block, labels }: { block: PreviewBlock; labels: Labels }) {
  const gap = { marginBottom: '0.9em' };
  if (block.kind === 'placeholder') {
    return (
      <div style={gap} className="rounded border border-dashed border-amber-500 bg-amber-50 px-[0.6em] py-[0.7em] text-center text-amber-950">
        <MarkedText text={block.text} labels={labels} />
        <span className="block text-[0.8em] text-amber-900">{labelOf(variableName(block.text), labels)} · filled in for each case</span>
      </div>
    );
  }
  const style = block.kind === 'clause' && !block.continued ? { ...gap, textIndent: '2em' } : gap;
  const className = {
    centered: 'text-center font-bold',
    title: 'text-center font-bold underline',
    plain: 'text-left',
    clause: 'text-justify',
  }[block.kind];
  return (
    <p style={style} className={`${className} break-words`}>
      <MarkedText text={block.text} labels={labels} />
    </p>
  );
}

interface PagePreviewProps {
  sections: BuildSection[];
  fields: BuildField[];
}

/** The template laid out as paper sheets, one sheet at a time (Prev/Next), so no scrolling is needed. */
export function PagePreview({ sections, fields }: PagePreviewProps) {
  const [expanded, setExpanded] = useState(false);
  const sheets = useMemo(() => paginateSections(sections), [sections]);
  const labels = useMemo<Labels>(() => new Map(fields.map((f) => [f.field_key, f.field_label])), [fields]);
  const paging = usePaging(sheets.length, 1);
  const { page, pageCount, setPage } = paging;

  useEffect(() => {
    if (!expanded) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setExpanded(false);
      if (event.key === 'ArrowLeft') setPage(Math.max(1, page - 1));
      if (event.key === 'ArrowRight') setPage(Math.min(pageCount, page + 1));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [expanded, page, pageCount, setPage]);

  const sheet = sheets[page - 1];
  if (!sheet) return <EmptyView title="No template text yet" hint="The draft appears once the build has finished." />;

  const frame = expanded ? 'fixed inset-0 z-50 flex flex-col bg-white p-4' : 'flex h-full min-h-0 flex-col';
  return (
    <div className={frame} {...(expanded ? { role: 'dialog', 'aria-modal': true, 'aria-label': 'Template page view' } : {})}>
      <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg bg-slate-200 p-3" style={{ containerType: 'size' }}>
        <div
          role="region"
          aria-label={`Template page ${paging.page} of ${paging.pageCount}`}
          className="overflow-hidden bg-white shadow-lg ring-1 ring-slate-300"
          style={{
            height: `min(100cqh, calc(100cqw * ${A4_HEIGHT} / ${A4_WIDTH}))`,
            aspectRatio: `${A4_WIDTH} / ${A4_HEIGHT}`,
            containerType: 'size',
            padding: '6% 8%',
          }}
        >
          <div className="h-full overflow-hidden font-serif text-slate-900" style={{ fontSize: `calc(100cqh / ${TEXT_LINES_ACROSS_SHEET})`, lineHeight: 1.5 }}>
            {sheet.blocks.map((block, index) => (
              <BlockView key={index} block={block} labels={labels} />
            ))}
          </div>
        </div>
      </div>
      <div className="flex shrink-0 items-center justify-between gap-3 pt-1">
        <p className="min-w-0 text-xs text-slate-600">
          <mark className="rounded bg-amber-200 px-1 text-amber-950">{'{{highlighted}}'}</mark> parts are filled in for each new case.
          Page breaks are estimates; Word sets the final layout.
        </p>
        <Button variant="secondary" className="shrink-0" onClick={() => setExpanded((value) => !value)}>
          {expanded ? 'Close (Esc)' : 'Full screen'}
        </Button>
      </div>
      <PagerBar label="Page" page={page} pageCount={pageCount} onChange={setPage} />
    </div>
  );
}
