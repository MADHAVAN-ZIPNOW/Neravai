interface StatCardProps {
  label: string;
  value: string;
  tone?: 'default' | 'good' | 'warn' | 'bad';
  /** One short line that says what the number means. */
  hint?: string;
}

/** A Fluent metric tile: white card, coloured status dot and number, quiet label. */
const TONES: Record<NonNullable<StatCardProps['tone']>, { dot: string; value: string }> = {
  default: { dot: 'bg-[#0f6cbd]', value: 'text-[#242424]' },
  good: { dot: 'bg-[#107c10]', value: 'text-[#0e700e]' },
  warn: { dot: 'bg-[#eaa300]', value: 'text-[#835b00]' },
  bad: { dot: 'bg-[#c50f1f]', value: 'text-[#b10e1c]' },
};

export function StatCard({ label, value, tone = 'default', hint }: StatCardProps) {
  const colors = TONES[tone];
  return (
    <div className="rounded-lg border border-[#e1dfdd] bg-white p-3 shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <p className="flex items-center gap-2 truncate text-[13px] font-medium text-[#616161]">
        <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${colors.dot}`} />
        {label}
      </p>
      <p className={`mt-1 truncate text-[26px] font-semibold leading-8 ${colors.value}`}>{value}</p>
      {hint && <p className="mt-0.5 line-clamp-2 break-words text-xs text-[#707070]">{hint}</p>}
    </div>
  );
}
