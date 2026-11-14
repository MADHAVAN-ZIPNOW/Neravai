import { Fragment } from 'react';
import { usePaging } from '../../../hooks/use-paging';
import { formatLabel } from '../../../lib/format';
import { PagerBar } from '../../../ui/pager';
import { TextPager } from '../../../ui/text-pager';
import { EmptyView } from '../../../ui/view-states';
import type { BuildSection } from '../types';

const VARIABLE = /(\{\{[^}]+\}\})/g;
const LONG_TEXT_CHARS = 1400;

/** Splits text so every {{variable}} can be highlighted. */
export function HighlightedText({ text }: { text: string }) {
  return (
    <>
      {text.split(VARIABLE).map((part, index) =>
        part.startsWith('{{') ? (
          <mark key={index} className="rounded bg-amber-200 px-1 text-amber-950">
            {part}
          </mark>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  );
}

/** One section at a time (name, type, text) so nothing needs scrolling. */
export function TemplateTab({ sections }: { sections: BuildSection[] }) {
  const paging = usePaging(sections.length, 1);
  const section = sections[paging.page - 1];
  if (!section) return <EmptyView title="No template text yet" hint="The draft appears once the build has finished." />;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <p className="shrink-0 text-sm font-semibold text-slate-900">
        {section.section_name} <span className="font-normal text-slate-600">({formatLabel(section.section_type)})</span>
      </p>
      <div className="min-h-0 flex-1 overflow-hidden">
        {section.text.length > LONG_TEXT_CHARS ? (
          <TextPager text={section.text} />
        ) : (
          <p className="whitespace-pre-wrap break-words text-sm leading-[22px] text-slate-800">
            <HighlightedText text={section.text} />
          </p>
        )}
      </div>
      <PagerBar label="Section" page={paging.page} pageCount={paging.pageCount} total={sections.length} onChange={paging.setPage} />
    </div>
  );
}
