import { Fragment, useEffect } from 'react';
import { formatLabel } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { TextPager } from '../../../ui/text-pager';
import { useSectionEdit } from '../hooks/use-section-edit';
import type { BuildSection } from '../types';

const VARIABLE = /(\{\{[^}]+\}\})/g;
const LONG_TEXT_CHARS = 1400;
const TAP_TARGET = 'min-h-12'; // 48 px, the minimum for every control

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

interface SectionPaneProps {
  section: BuildSection;
  buildId: string;
  /** True only while the build is ready for review: that is the only time the text can be changed. */
  editable: boolean;
  onChanged: () => void;
  /** Tells the tab when a box is open, so it can keep the Prev / Next buttons still and no typed text is lost. */
  onEditingChange: (editing: boolean) => void;
}

/** One section: its name and text, and a box to edit that text (Save edit, Cancel, Revert to original). */
export function SectionPane({ section, buildId, editable, onChanged, onEditingChange }: SectionPaneProps) {
  const edit = useSectionEdit({ buildId, sectionId: section.section_id, onChanged });

  useEffect(() => {
    onEditingChange(edit.editing);
    return () => onEditingChange(false);
  }, [edit.editing, onEditingChange]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-sm font-semibold text-slate-900">
          {section.section_name} <span className="font-normal text-slate-600">({formatLabel(section.section_type)})</span>
          {section.edited && (
            <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">Edited</span>
          )}
        </p>
        {editable && !edit.editing && (
          <Button variant="secondary" className={TAP_TARGET} onClick={() => edit.start(section.text)}>
            Edit text
          </Button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-hidden">
        {edit.editing ? (
          <textarea
            aria-label="Edit section text"
            value={edit.draft}
            disabled={edit.busy}
            spellCheck={false}
            onChange={(event) => edit.setDraft(event.target.value)}
            className="h-full w-full resize-none rounded-md border border-slate-300 p-2 text-sm leading-[22px] text-slate-800 focus:border-blue-700 focus:outline-none disabled:bg-slate-50"
          />
        ) : section.text.length > LONG_TEXT_CHARS ? (
          <TextPager text={section.text} />
        ) : (
          <p className="whitespace-pre-wrap break-words text-sm leading-[22px] text-slate-800">
            <HighlightedText text={section.text} />
          </p>
        )}
      </div>

      {edit.editing && (
        <div className="shrink-0">
          {edit.error && (
            <p role="alert" className="break-words pt-1 text-sm text-red-700">
              {edit.error}
            </p>
          )}
          <div className="flex flex-wrap gap-2 py-1">
            <Button className={TAP_TARGET} disabled={edit.busy || edit.draft.trim() === ''} onClick={() => void edit.save()}>
              {edit.busy ? 'Saving…' : 'Save edit'}
            </Button>
            <Button variant="secondary" className={TAP_TARGET} disabled={edit.busy} onClick={edit.cancel}>
              Cancel
            </Button>
            {section.edited && (
              <Button variant="secondary" className={TAP_TARGET} disabled={edit.busy} onClick={() => void edit.revert()}>
                Revert to original
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
