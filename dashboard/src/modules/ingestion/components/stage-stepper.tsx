import { formatDuration, formatLabel } from '../../../lib/format';
import type { JobEvent, JobStatus } from '../services/ingestion-types';

type StageState = 'done' | 'current' | 'failed' | 'pending';

const FINISHED: JobStatus[] = ['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'SUPERSEDED', 'ARCHIVED'];
const BROKEN: JobStatus[] = ['FAILED', 'DEAD_LETTER'];

interface StepperProps {
  stages: string[];
  currentStage: string | null;
  jobStatus: JobStatus;
  events?: JobEvent[];
  compact?: boolean;
}

function stageStates({ stages, currentStage, jobStatus }: StepperProps): StageState[] {
  if (FINISHED.includes(jobStatus)) return stages.map(() => 'done');
  const currentIndex = currentStage ? stages.indexOf(currentStage) : -1;
  const broken = BROKEN.includes(jobStatus);
  return stages.map((_, index) => {
    if (index < currentIndex) return 'done';
    if (index === currentIndex) return broken ? 'failed' : 'current';
    return 'pending';
  });
}

function latestDurations(events: JobEvent[]): Map<string, number> {
  const durations = new Map<string, number>();
  events.forEach((event) => {
    if (event.duration_ms !== null) durations.set(event.stage, event.duration_ms);
  });
  return durations;
}

const SEGMENT_COLORS: Record<StageState, string> = {
  done: 'bg-green-500',
  current: 'bg-blue-600 animate-pulse',
  failed: 'bg-red-600',
  pending: 'bg-slate-200',
};

const CIRCLE_COLORS: Record<StageState, string> = {
  done: 'bg-green-600 text-white',
  current: 'bg-blue-700 text-white ring-4 ring-blue-200',
  failed: 'bg-red-700 text-white',
  pending: 'bg-slate-200 text-slate-600',
};

const STATE_TEXT: Record<StageState, string> = {
  done: 'completed',
  current: 'in progress',
  failed: 'failed',
  pending: 'waiting',
};

function CompactStepper(props: StepperProps) {
  const states = stageStates(props);
  const doneCount = states.filter((state) => state === 'done').length;
  const summary = FINISHED.includes(props.jobStatus)
    ? 'All stages complete'
    : `Stage ${Math.min(doneCount + 1, props.stages.length)} of ${props.stages.length}: ${formatLabel(props.currentStage ?? 'waiting')}`;
  return (
    <div>
      <div className="flex gap-0.5" aria-hidden="true">
        {states.map((state, index) => (
          <span key={props.stages[index]} className={`h-2 flex-1 rounded-sm ${SEGMENT_COLORS[state]}`} />
        ))}
      </div>
      <p className="mt-1 text-xs text-slate-600">{summary}</p>
    </div>
  );
}

export function StageStepper(props: StepperProps) {
  if (props.compact) return <CompactStepper {...props} />;
  const states = stageStates(props);
  const durations = latestDurations(props.events ?? []);

  return (
    <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {props.stages.map((stage, index) => {
        const state = states[index];
        const duration = durations.get(stage);
        return (
          <li key={stage} className="flex items-center gap-3 rounded-md border border-slate-200 p-2">
            <span
              aria-hidden="true"
              className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${CIRCLE_COLORS[state]}`}
            >
              {state === 'done' ? '✓' : state === 'failed' ? '!' : index + 1}
            </span>
            <span className="min-w-0">
              <span className="block break-words text-sm font-medium text-slate-900">{formatLabel(stage)}</span>
              <span className="block text-xs text-slate-600">
                {STATE_TEXT[state]}
                {duration !== undefined && ` · ${formatDuration(duration)}`}
              </span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}
