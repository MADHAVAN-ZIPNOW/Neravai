interface StatCardProps {
  label: string;
  value: string;
  tone?: 'default' | 'good' | 'warn' | 'bad';
}

const TONES: Record<NonNullable<StatCardProps['tone']>, string> = {
  default: 'border-slate-200 bg-white text-slate-900',
  good: 'border-green-200 bg-green-50 text-green-800',
  warn: 'border-amber-200 bg-amber-50 text-amber-800',
  bad: 'border-red-200 bg-red-50 text-red-800',
};

export function StatCard({ label, value, tone = 'default' }: StatCardProps) {
  return (
    <div className={`rounded-lg border p-3 shadow-sm ${TONES[tone]}`}>
      <p className="truncate text-sm text-slate-600">{label}</p>
      <p className="mt-0.5 truncate text-2xl font-semibold">{value}</p>
    </div>
  );
}
