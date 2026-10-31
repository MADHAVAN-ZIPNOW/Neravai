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

const CELL_COLORS: Record<StageState, string> = {
  done: 'border-green-300 bg-green-50',
  current: 'border-blue-500 bg-blue-50 ring-2 ring-blue-200',
  failed: 'border-red-400 bg-red-50',
  pending: 'border-slate-200 bg-white',
};

const MARK_COLORS: Record<StageState, string> = {
  done: 'bg-green-600 text-white',
  current: 'bg-blue-700 text-white',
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
      <p className="mt-1 truncate text-xs text-slate-600">{summary}</p>
    </div>
  );
}

/** Full stepper: all stages as a dense grid across the width (5 columns), fixed-height cells. */
export function StageStepper(props: StepperProps) {
  if (props.compact) return <CompactStepper {...props} />;
  const states = stageStates(props);
  const durations = latestDurations(props.events ?? []);

  return (
    <ol className="grid shrink-0 grid-cols-3 gap-1.5 md:grid-cols-5">
      {props.stages.map((stage, index) => {
        const state = states[index];
        const duration = durations.get(stage);
        return (
          <li key={stage} className={`flex h-11 items-center gap-2 overflow-hidden rounded-md border px-2 ${CELL_COLORS[state]}`}>
            <span
              aria-hidden="true"
              className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${MARK_COLORS[state]}`}
            >
              {state === 'done' ? '✓' : state === 'failed' ? '!' : index + 1}
            </span>
            <span className="min-w-0 leading-tight">
              <span className="block truncate text-xs font-medium text-slate-900" title={formatLabel(stage)}>
                {formatLabel(stage)}
              </span>
              <span className="block truncate text-[11px] text-slate-600">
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
