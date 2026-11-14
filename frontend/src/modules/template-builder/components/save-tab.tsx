import { useState, type ReactNode } from 'react';
import { useRole } from '../../../hooks/role';
import { Button } from '../../../ui/button';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { useBuildActions } from '../hooks/use-build-actions';
import type { BuildDetail } from '../types';
import { AdvancedOptions } from './advanced-options';

interface SaveTabProps {
  build: BuildDetail;
  onChanged: () => void;
  onDiscarded: () => void;
}

function describeResult(build: BuildDetail): string {
  const { match } = build.report;
  const name = build.final_name ?? 'this template';
  const version = build.final_version ? ` v${build.final_version}` : '';
  const base = match.base_template_name ?? 'an existing template';
  if (match.decision === 'new_variant') return `New variant of ${base}: ${name}${version}.`;
  if (match.decision === 'new_version') return `New version${version} of ${base}.`;
  return `New template: ${name}${version}.`;
}

export function SaveTab({ build, onChanged, onDiscarded }: SaveTabProps) {
  const { isAdmin, canUpload } = useRole();
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const actions = useBuildActions({ buildId: build.id, templateId: build.template_id, onChanged, onDiscarded });
  const { report } = build;
  const { match } = report;
  const duplicate = match.decision === 'duplicate';
  const blocked = report.recommendation === 'blocked';
  const editable = canUpload && build.status === 'ready_for_review';
  const done = actions.published !== null || build.status === 'saved' || build.status === 'discarded';
  const problems = [
    ...report.flags.filter((flag) => flag.severity === 'blocker').map((flag) => flag.message),
    ...report.checks.filter((check) => check.status === 'fail').map((check) => `${check.name}: ${check.details}`),
  ];

  let body: ReactNode;
  if (actions.published) {
    body = <p role="status" className="text-sm font-medium text-green-800">{actions.published}</p>;
  } else if (build.status === 'saved' || build.status === 'discarded') {
    body = <p className="text-sm text-slate-700">{build.status === 'saved' ? 'This build was already saved.' : 'This upload was deleted.'}</p>;
  } else if (duplicate) {
    body = (
      <p className="text-sm text-slate-900">
        This is the same as {match.base_template_name ?? 'a stored template'} v{match.base_version ?? '?'}. There is nothing new to add.
      </p>
    );
  } else if (blocked) {
    body = (
      <div className="min-h-0 text-sm text-red-800">
        <p className="font-medium">This cannot be saved yet:</p>
        <ul className="list-disc pl-5">
          {problems.slice(0, 4).map((text) => (
            <li key={text} className="line-clamp-2 break-words">
              {text}
            </li>
          ))}
          {problems.length === 0 && <li>Open the Checks tab to see what must be fixed.</li>}
        </ul>
      </div>
    );
  } else {
    body = (
      <div className="flex flex-col gap-1 text-sm">
        <p className="font-semibold text-slate-900">{describeResult(build)}</p>
        <p className="line-clamp-3 break-words text-slate-700">{match.reason}</p>
        {!isAdmin && <p className="text-xs text-slate-600">An admin publishes it for users.</p>}
      </div>
    );
  }

  const showPrimary = !done && !duplicate && !blocked && editable;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-hidden">
      {body}
      {actions.error && (
        <p role="alert" className="line-clamp-3 shrink-0 break-words text-sm text-red-700" title={actions.error}>
          {actions.error}
        </p>
      )}
      {actions.message && <p role="status" className="line-clamp-2 shrink-0 break-words text-sm text-green-800">{actions.message}</p>}
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {showPrimary && isAdmin && (
          <Button className="bg-emerald-700 hover:bg-emerald-800" disabled={actions.busy} onClick={() => void actions.publish()}>
            Publish for users
          </Button>
        )}
        {showPrimary && !isAdmin && (
          <Button className="bg-violet-700 hover:bg-violet-800" disabled={actions.busy} onClick={() => void actions.save({}, 'ready_for_legal_review')}>
            Send for legal review
          </Button>
        )}
        {blocked && build.status === 'failed' && canUpload && (
          <Button className="bg-orange-700 hover:bg-orange-800" disabled={actions.busy} onClick={() => void actions.retry()}>
            Retry
          </Button>
        )}
        {canUpload && !done && (
          <Button variant={duplicate || blocked ? 'danger' : 'secondary'} disabled={actions.busy} onClick={() => setConfirmDiscard(true)}>
            Delete this upload
          </Button>
        )}
      </div>
      {showPrimary && (
        <div className="min-h-0 flex-1 overflow-hidden">
          <button type="button" aria-expanded={advancedOpen} onClick={() => setAdvancedOpen((open) => !open)} className="min-h-11 text-sm font-medium text-blue-700 underline">
            {advancedOpen ? 'Hide advanced options' : 'Advanced options'}
          </button>
          {advancedOpen && <AdvancedOptions build={build} actions={actions} editable={editable} />}
        </div>
      )}
      {confirmDiscard && (
        <ConfirmDialog
          title="Delete this upload?"
          message="The draft will be thrown away. The uploaded file is not added as a template."
          confirmLabel="Delete"
          busy={actions.busy}
          onCancel={() => setConfirmDiscard(false)}
          onConfirm={() => {
            setConfirmDiscard(false);
            void actions.discard();
          }}
        />
      )}
    </div>
  );
}
