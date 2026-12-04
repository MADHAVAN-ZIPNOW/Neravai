import { useState } from 'react';
import { usePaging } from '../../../hooks/use-paging';
import { PagerBar } from '../../../ui/pager';
import { EmptyView } from '../../../ui/view-states';
import type { BuildSection } from '../types';
import { SectionPane } from './section-pane';

interface TemplateTabProps {
  sections: BuildSection[];
  buildId: string;
  /** True while the build is ready for review: then each section's text can be edited. */
  editable: boolean;
  onChanged: () => void;
}

/** One section at a time (name, type, text) so nothing needs scrolling. */
export function TemplateTab({ sections, buildId, editable, onChanged }: TemplateTabProps) {
  const paging = usePaging(sections.length, 1);
  const [editing, setEditing] = useState(false);
  const section = sections[paging.page - 1];
  if (!section) return <EmptyView title="No template text yet" hint="The draft appears once the build has finished." />;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <SectionPane
        key={section.section_id}
        section={section}
        buildId={buildId}
        editable={editable}
        onChanged={onChanged}
        onEditingChange={setEditing}
      />
      {/* while a box is open the page buttons are disabled, so moving to another section cannot throw the typing away */}
      <fieldset disabled={editing} className="m-0 min-w-0 border-0 p-0">
        <PagerBar label="Section" page={paging.page} pageCount={paging.pageCount} total={sections.length} onChange={paging.setPage} />
      </fieldset>
    </div>
  );
}
