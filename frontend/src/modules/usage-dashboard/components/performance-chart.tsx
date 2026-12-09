import type { TimeseriesPoint } from '../types';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const W = 400;
const H = 150;
const PAD = { l: 26, r: 10, t: 14, b: 20 };

/** Questions by day of the week over the chosen period. */
export function PerformanceChart({ points }: { points: TimeseriesPoint[] }) {
  const sums = DAYS.map(() => 0);
  for (const p of points) sums[(new Date(`${p.date}T00:00:00`).getDay() + 6) % 7] += p.questions;
  const max = Math.max(4, Math.ceil(Math.max(...sums) / 4) * 4);
  const x = (i: number) => PAD.l + (i / 6) * (W - PAD.l - PAD.r);
  const y = (v: number) => PAD.t + (1 - v / max) * (H - PAD.t - PAD.b);
  const line = sums.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const peak = sums.indexOf(Math.max(...sums));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Questions by day of the week" className="h-full w-full">
      {[0, 0.25, 0.5, 0.75, 1].map((f) => (
        <g key={f}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(max * f)} y2={y(max * f)} stroke="#edebe9" />
          <text x={PAD.l - 5} y={y(max * f) + 3} textAnchor="end" fontSize="9" fill="#616161">{Math.round(max * f)}</text>
        </g>
      ))}
      {DAYS.map((d, i) => <text key={d} x={x(i)} y={H - 5} textAnchor="middle" fontSize="9" fill="#616161">{d}</text>)}
      <defs><linearGradient id="perfFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8b5cf6" stopOpacity="0.45" /><stop offset="1" stopColor="#8b5cf6" stopOpacity="0" /></linearGradient><linearGradient id="perfLine" x1="0" x2="1"><stop offset="0" stopColor="#14b8a6" /><stop offset="0.5" stopColor="#8b5cf6" /><stop offset="1" stopColor="#ec4899" /></linearGradient></defs>
      <path d={`${line} L${x(6)},${y(0)} L${x(0)},${y(0)} Z`} fill="url(#perfFill)" />
      <path d={line} fill="none" stroke="url(#perfLine)" strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
      {sums.map((v, i) => <circle key={DAYS[i]} cx={x(i)} cy={y(v)} r="2.8" fill="#fff" stroke="#8b5cf6" strokeWidth="1.8" />)}
      <g transform={`translate(${x(peak)} ${y(sums[peak]) - 9})`}>
        <rect x="-10" y="-9" width="20" height="14" rx="3" fill="#ec4899" />
        <text y="2" textAnchor="middle" fontSize="9" fontWeight="700" fill="#fff">{sums[peak]}</text>
      </g>
    </svg>
  );
}
