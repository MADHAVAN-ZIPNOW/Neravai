interface StatCardProps {
  label: string;
  value: string;
  tone?: 'default' | 'good' | 'warn' | 'bad';
  /** One short line that says what the number means. */
  hint?: string;
}

const TONES: Record<NonNullable<StatCardProps['tone']>, string> = {
  default: 'border-slate-200 bg-white text-slate-900',
  good: 'border-green-200 bg-green-50 text-green-800',
  warn: 'border-amber-200 bg-amber-50 text-amber-800',
  bad: 'border-red-200 bg-red-50 text-red-800',
};

export function StatCard({ label, value, tone = 'default', hint }: StatCardProps) {
  return (
    <div className={`rounded-lg border p-3 shadow-sm ${TONES[tone]}`}>
      <p className="truncate text-sm text-slate-600">{label}</p>
      <p className="mt-0.5 truncate text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-0.5 line-clamp-2 break-words text-xs text-slate-600">{hint}</p>}
    </div>
  );
}
