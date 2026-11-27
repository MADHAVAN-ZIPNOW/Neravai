import { FEATURE_OPTIONS, MAX_CUSTOM_DAYS, RANGE_OPTIONS, type DashboardQuery, type FeatureFilter, type RangeKey } from '../types';

const FIELD = 'min-h-9 rounded border border-[#c8c6c4] bg-white px-3 text-sm text-[#242424] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#0f6cbd]';

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

/** Why a custom range cannot be used yet, or null when it is fine. */
export function customRangeProblem(from?: string, to?: string): string | null {
  if (!from || !to) return 'Pick a start and an end date';
  if (from > to) return 'The start date must not be after the end date';
  if (to > todayIso()) return 'The end date cannot be in the future';
  const days = (Date.parse(to) - Date.parse(from)) / 86_400_000 + 1;
  if (days > MAX_CUSTOM_DAYS) return `Pick at most ${MAX_CUSTOM_DAYS} days`;
  return null;
}

interface FilterBarProps {
  value: DashboardQuery;
  onChange: (next: DashboardQuery) => void;
}

export function FilterBar({ value, onChange }: FilterBarProps) {
  const custom = value.range === 'custom';
  const problem = custom ? customRangeProblem(value.from, value.to) : null;
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex flex-col text-xs font-medium text-[#616161]">
        Date range
        <select
          value={value.range}
          onChange={(event) => {
            const range = event.target.value as RangeKey | 'custom';
            onChange(range === 'custom' ? { ...value, range, from: value.from ?? todayIso(), to: value.to ?? todayIso() } : { ...value, range });
          }}
          className={FIELD}
        >
          {RANGE_OPTIONS.map((option) => (
            <option key={option.key} value={option.key}>
              {option.label}
            </option>
          ))}
          <option value="custom">Custom range…</option>
        </select>
      </label>
      {custom && (
        <>
          <label className="flex flex-col text-xs font-medium text-[#616161]">
            From
            <input type="date" value={value.from ?? ''} max={todayIso()} onChange={(e) => onChange({ ...value, from: e.target.value })} className={FIELD} />
          </label>
          <label className="flex flex-col text-xs font-medium text-[#616161]">
            To
            <input type="date" value={value.to ?? ''} max={todayIso()} onChange={(e) => onChange({ ...value, to: e.target.value })} className={FIELD} />
          </label>
        </>
      )}
      <label className="flex flex-col text-xs font-medium text-[#616161]">
        Feature
        <select value={value.feature} onChange={(event) => onChange({ ...value, feature: event.target.value as FeatureFilter })} className={FIELD}>
          {FEATURE_OPTIONS.map((option) => (
            <option key={option.key} value={option.key}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      {problem && (
        <p role="alert" className="basis-full text-sm text-[#b10e1c]">
          {problem}
        </p>
      )}
    </div>
  );
}
