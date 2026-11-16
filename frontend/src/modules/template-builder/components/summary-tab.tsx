import type { ReactNode } from 'react';
import { formatDateTime, formatLabel, formatNumber, formatPercent } from '../../../lib/format';
import { PagedList } from '../../../ui/paged-list';
import { StatusBadge } from '../../../ui/status-badge';
import { TextPager } from '../../../ui/text-pager';
import { EmptyView } from '../../../ui/view-states';
import type { BuildDetail } from '../types';

const SUGGESTION_TEXT: Record<string, string> = {
  duplicate: 'This looks like a copy of a template we already have.',
  new_template: 'This is a new kind of petition, so a new template is suggested.',
  new_version: 'This looks like a newer version of an existing template.',
  new_variant: 'This looks like a different style of an existing template.',
};

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-slate-100 py-1.5 text-sm">
      <dt className="shrink-0 text-slate-600">{label}</dt>
      <dd className="min-w-0 truncate text-right font-medium text-slate-900">{children}</dd>
    </div>
  );
}

export function SummaryTab({ build }: { build: BuildDetail }) {
  const { report } = build;
  const match = report.match;
  const grounds = report.grounds;
  const groundsLine =
    grounds && grounds.types.length > 0
      ? `${grounds.types.map((item) => `${formatLabel(item.ground)} (${item.mentions})`).join(', ')} · ${grounds.dated_events} dated events`
      : null;
  const notes = [...report.identity.notes, ...report.extraction.warnings].join('\n');

  return (
    <div className="grid h-full min-h-0 gap-4 md:grid-cols-2">
      <div className="min-h-0 overflow-hidden">
        <div className="mb-2" role="progressbar" aria-valuenow={build.progress} aria-valuemin={0} aria-valuemax={100} aria-label="Build progress">
          <div className="h-3 overflow-hidden rounded-full bg-slate-200">
            <div className="h-full rounded-full bg-emerald-600 transition-all" style={{ width: `${build.progress}%` }} />
          </div>
          <p className="mt-1 text-xs text-slate-600">
            {build.stage ? formatLabel(build.stage) : 'Waiting'} · {build.progress}%
          </p>
        </div>
        <dl>
          <Row label="Status"><StatusBadge status={build.status} /></Row>
          <Row label="Confidence">{formatPercent(report.confidence)}</Row>
          <Row label="Recommendation">{report.recommendation === 'blocked' ? 'Blocked - fix issues first' : 'Ready for review'}</Row>
          <Row label="Petition type">{report.identity.petition_type ?? '—'}</Row>
          <Row label="Language / court">{report.identity.language ?? '—'} · {report.identity.jurisdiction ?? '—'}</Row>
          <Row label="Read from">{report.extraction.method} · {formatNumber(report.extraction.pages)} pages</Row>
          {groundsLine && <Row label="Grounds detected">{groundsLine}</Row>}
          <Row label="Sections / variables">{report.stats.sections} / {report.stats.variables}</Row>
          <Row label="Facts removed">{report.stats.facts_removed}</Row>
          <Row label="Started">{formatDateTime(build.created_at)}</Row>
        </dl>
      </div>

      <div className="flex min-h-0 flex-col overflow-hidden">
        <p className="shrink-0 text-sm font-semibold text-slate-900">Suggestion: {formatLabel(match.decision)}</p>
        <p className="shrink-0 text-sm text-slate-700">{SUGGESTION_TEXT[match.decision] ?? match.reason}</p>
        <p className="shrink-0 text-xs text-slate-600">
          Similarity {formatPercent(match.similarity)}
          {match.base_template_name && ` · closest: ${match.base_template_name} v${match.base_version ?? '?'}`}
        </p>
        <p className="mt-2 shrink-0 text-xs font-semibold text-slate-700">Changed sections ({match.changes.length})</p>
        <div className="min-h-0 flex-1">
          <PagedList
            items={match.changes}
            itemHeight={32}
            rowKey={(item) => `${item.change}-${item.section}`}
            empty={<EmptyView title="No section changes" />}
            renderItem={(item) => (
              <p className="flex h-full items-center gap-2 text-sm">
                <span className="rounded bg-violet-100 px-2 text-xs text-violet-900">{item.change}</span>
                <span className="truncate" title={item.section}>{item.section}</span>
              </p>
            )}
          />
        </div>
        {notes && (
          <div className="mt-1 h-24 shrink-0 border-t border-slate-200 pt-1">
            <TextPager text={notes} />
          </div>
        )}
      </div>
    </div>
  );
}
