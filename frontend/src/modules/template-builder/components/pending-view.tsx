import { useRole } from '../../../hooks/role';
import { Button } from '../../../ui/button';
import { ProgressBar, Spinner } from '../../../ui/view-states';
import { useBuildActions } from '../hooks/use-build-actions';
import type { BuildSummary } from '../types';

interface PendingViewProps {
  build: BuildSummary;
  onChanged: () => void;
  onDiscarded: () => void;
}

/** Shown while a build has no report yet: still working, or failed (then Retry / Discard). */
export function PendingView({ build, onChanged, onDiscarded }: PendingViewProps) {
  const { canUpload } = useRole();
  const actions = useBuildActions({ buildId: build.id, templateId: build.template_id, onChanged, onDiscarded });
  const failed = build.status === 'failed';

  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
      {failed ? (
        <p className="text-sm text-slate-800">This build did not finish.</p>
      ) : (
        <div role="status" className="flex w-full max-w-sm flex-col items-center gap-3">
          <Spinner />
          <p className="text-sm text-[#424242]">Building the template: {build.stage ?? 'waiting'} &middot; {build.progress}%</p>
          <ProgressBar value={build.progress} label="Build progress" />
        </div>
      )}
      {actions.error && <p role="alert" className="line-clamp-3 break-words text-sm text-red-700">{actions.error}</p>}
      {failed && canUpload && (
        <div className="flex gap-2">
          <Button variant="secondary" disabled={actions.busy} onClick={() => void actions.retry()}>
            Retry
          </Button>
          <Button variant="danger" disabled={actions.busy} onClick={() => void actions.discard()}>
            Discard
          </Button>
        </div>
      )}
    </div>
  );
}
