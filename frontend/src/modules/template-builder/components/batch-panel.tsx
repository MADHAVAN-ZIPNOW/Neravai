import { useEffect, useRef, useState } from 'react';
import { formatLabel } from '../../../lib/format';
import { PagedList } from '../../../ui/paged-list';
import { SubTabs } from '../../../ui/sub-tabs';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { isUnpacking, useBatchStatus } from '../hooks/use-batch-status';
import type { BatchUpload, UploadPhase } from '../hooks/use-batch-upload';
import type { FileIssue } from '../lib/check-files';
import type { BatchStatus, RefinedGroup } from '../types';

type TabId = 'groups' | 'issues';

const GROUP_ROW = 56;
const ISSUE_ROW = 84;
const KIND_LABEL: Record<FileIssue['kind'], string> = { skipped: 'Not sent', rejected: 'Refused', duplicate: 'Already uploaded' };

/** Where the unpacking of a ZIP stands, in plain words; '' when the batch did not come from a ZIP. */
function unpackText(status: BatchStatus): string {
  const unpack = status.unpack;
  if (status.unpack_status === 'queued') return 'Unpacking: waiting to start.';
  if (status.unpack_status === 'running') {
    const read = unpack ? unpack.accepted + unpack.duplicates_total + unpack.rejected_total : 0;
    return unpack && unpack.found > 0 ? `Unpacking: ${read} of ${unpack.found} files read.` : 'Unpacking: reading the ZIP…';
  }
  if (status.unpack_status === 'done' && unpack) return `Unpacked: ${unpack.found} files found, ${unpack.accepted} added.`;
  return '';
}

/** In plain words: where the comparison of petitions of the same kind stands. */
function refineText(status: BatchStatus, uploadPhase: UploadPhase): string {
  const groups = status.refined_groups.length;
  if (status.unpack_status === 'failed') return '';
  if (status.refine_status === 'waiting' && !status.closed && status.unpack_status === 'none') {
    return uploadPhase === 'sending'
      ? 'Waiting for the upload to finish before comparing the petitions.'
      : 'The upload stopped before the last file, so these petitions will not be compared.';
  }
  if (status.refine_status === 'waiting') return 'Waiting for every petition to finish before comparing them.';
  if (status.refine_status === 'running') return 'Comparing petitions of the same kind…';
  if (status.refine_status === 'done') return `Done: ${groups} group${groups === 1 ? '' : 's'} refined.`;
  return 'No comparison was needed for this batch.';
}

function Count({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className={`min-w-20 rounded-lg px-3 py-1.5 ${tone}`}>
      <p className="text-lg font-semibold leading-6">{value}</p>
      <p className="text-xs">{label}</p>
    </div>
  );
}

function GroupRow({ group }: { group: RefinedGroup }) {
  return (
    <div className="flex h-full flex-col justify-center px-2">
      <p className="truncate text-sm font-medium text-slate-900" title={formatLabel(group.petition_type)}>
        {formatLabel(group.petition_type)} · {group.language}
      </p>
      <p className="text-xs text-slate-600">
        {group.builds} petition{group.builds === 1 ? '' : 's'} · {group.common_sentences} common sentence
        {group.common_sentences === 1 ? '' : 's'}
      </p>
    </div>
  );
}

function IssueRow({ issue }: { issue: FileIssue }) {
  return (
    <div className="flex h-full flex-col justify-center gap-0.5 px-2">
      <p className="flex items-center gap-2">
        <span className="shrink-0 rounded bg-amber-100 px-1.5 text-xs font-medium text-amber-900">{KIND_LABEL[issue.kind]}</span>
        <span className="min-w-0 truncate text-sm font-medium text-slate-900" title={issue.fileName}>
          {issue.fileName}
        </span>
      </p>
      <p className="line-clamp-3 break-words text-xs text-slate-700" title={issue.reason}>
        {issue.reason}
      </p>
    </div>
  );
}

/** Files of a ZIP the server listed (it caps each list), as rows like the ones from the single-file upload. */
function zipIssues(status: BatchStatus | null): FileIssue[] {
  const unpack = status?.unpack;
  if (!unpack) return [];
  return [
    ...unpack.duplicates.map((item) => ({ fileName: item.file_name, reason: item.reason, kind: 'duplicate' as const })),
    ...unpack.rejected.map((item) => ({ fileName: item.file_name, reason: item.reason, kind: 'rejected' as const })),
  ];
}

interface BatchPanelProps {
  upload: BatchUpload;
  /** Called when the batch grows or its comparison finishes, so the builds list shows the new and refined petitions. */
  onChanged: () => void;
}

/** Progress of the last batch: unpacking, counts, the same-kind comparison, its groups, and files that were not added. */
export function BatchPanel({ upload, onChanged }: BatchPanelProps) {
  const { data: status, error, loading, reload } = useBatchStatus(upload.batchId);
  const [tab, setTab] = useState<TabId>('groups');
  const lastRefine = useRef<string | null>(null);
  const lastTotal = useRef<number | null>(null);
  const refine = status?.refine_status ?? null;
  const total = status?.total ?? null;

  useEffect(() => {
    if (refine === 'done' && lastRefine.current !== null && lastRefine.current !== 'done') onChanged();
    lastRefine.current = refine;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refine]);

  useEffect(() => {
    if (total !== null && lastTotal.current !== null && lastTotal.current !== total) onChanged();
    lastTotal.current = total;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [total]);

  // the server closes the batch with the last chunk; look again once the upload is over, whatever the last poll saw
  useEffect(() => {
    if (upload.phase === 'done') reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [upload.phase]);

  if (upload.batchId !== null && loading && !status) return <LoadingView />;
  if (upload.batchId !== null && error && !status) return <ErrorView message={error} onRetry={reload} />;

  const issues = [...upload.issues, ...zipIssues(status)];
  const unpack = status?.unpack ?? null;
  const ownDuplicates = upload.issues.filter((issue) => issue.kind === 'duplicate').length;
  const duplicates = ownDuplicates + (unpack?.duplicates_total ?? 0);
  const notAdded = upload.issues.length - ownDuplicates + (unpack?.rejected_total ?? 0);
  const listed = issues.length;
  const capped = unpack !== null && listed < duplicates + notAdded;
  const groups = status?.refined_groups ?? [];
  const unpackLine = status ? unpackText(status) : '';
  const refineLine = status ? refineText(status, upload.phase) : '';

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <p className="shrink-0 text-sm font-semibold text-slate-900">
        {status ? `Batch ${status.batch_id} · ${status.total} petition${status.total === 1 ? '' : 's'}` : 'Nothing was added'}
        {status && isUnpacking(status) && ' so far'}
      </p>
      <div className="flex shrink-0 flex-wrap gap-2">
        {status && (
          <>
            <Count label="Queued" value={status.queued} tone="bg-slate-100 text-slate-900" />
            <Count label="Running" value={status.running} tone="bg-blue-100 text-blue-900" />
            <Count label="Ready" value={status.ready} tone="bg-emerald-100 text-emerald-900" />
            <Count label="Failed" value={status.failed} tone="bg-rose-100 text-rose-900" />
          </>
        )}
        <Count label="Duplicates" value={duplicates} tone="bg-amber-100 text-amber-900" />
        <Count label="Not added" value={notAdded} tone="bg-orange-100 text-orange-900" />
      </div>
      {unpackLine && <p className="shrink-0 text-sm text-slate-800">{unpackLine}</p>}
      {status?.unpack_status === 'failed' && (
        <p role="alert" className="shrink-0 break-words text-sm text-red-700">
          {status.unpack_error ?? 'The ZIP could not be unpacked.'}
        </p>
      )}
      {refineLine && <p className="shrink-0 text-sm text-slate-800">{refineLine}</p>}
      <SubTabs<TabId>
        label="Batch details"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'groups', label: 'Groups', color: 'indigo', count: groups.length },
          { id: 'issues', label: 'Skipped and duplicates', color: 'orange', count: duplicates + notAdded },
        ]}
      />
      {tab === 'issues' && capped && (
        <p className="shrink-0 text-xs text-slate-600">
          Showing the first {listed} of {duplicates + notAdded}. The counts above are the full numbers.
        </p>
      )}
      <div className="min-h-0 flex-1">
        {tab === 'groups' ? (
          <PagedList
            items={groups}
            itemHeight={GROUP_ROW}
            rowKey={(group) => `${group.petition_type}|${group.language}`}
            empty={<EmptyView title="No groups yet" hint="Groups appear once the petitions of one kind have been compared." />}
            renderItem={(group) => <GroupRow group={group} />}
          />
        ) : (
          <PagedList
            items={issues}
            itemHeight={ISSUE_ROW}
            rowKey={(issue) => `${issue.kind}|${issue.fileName}`}
            empty={<EmptyView title="Nothing skipped" hint="Every file was added." />}
            renderItem={(issue) => <IssueRow issue={issue} />}
          />
        )}
      </div>
    </div>
  );
}
