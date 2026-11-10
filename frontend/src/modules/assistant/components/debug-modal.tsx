import { Modal } from '../../../ui/modal';
import { TextPager } from '../../../ui/text-pager';
import type { CaseView } from '../types';

/** Advanced view: the raw case as the server sees it. Not shown to the lawyer in the normal screens. */
export function DebugModal({ view, onClose }: { view: CaseView; onClose: () => void }) {
  return (
    <Modal title="Advanced · case data (debug)" onClose={onClose}>
      <TextPager text={JSON.stringify(view, null, 2)} />
    </Modal>
  );
}
