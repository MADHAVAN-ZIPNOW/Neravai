import { useState } from 'react';
import type { TimeseriesPoint } from '../types';

const W = 640;
const H = 260;
const PAD = { top: 12, right: 16, bottom: 28, left: 36 };
const SERIES = [
  { key: 'questions', label: 'Questions', color: '#0f6cbd' },
  { key: 'documents', label: 'Documents', color: '#7b4fb8' },
] as const;

function niceMax(value: number): number {
  // A multiple of 4, so the four grid steps (0, 25%, 50%, 75%, 100%) are all whole numbers.
  const step = value > 100 ? 20 : 4;
  return Math.max(step, Math.ceil(value / step) * step);
}

function shortDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString('en', { month: 'short', day: 'numeric' });
}

export function UsageChart({ points }: { points: TimeseriesPoint[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = niceMax(Math.max(...points.flatMap((p) => [p.questions, p.documents]), 1));
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (i / Math.max(points.length - 1, 1)) * innerW;
  const y = (v: number) => PAD.top + innerH - (v / max) * innerH;
  const path = (key: 'questions' | 'documents') =>
    points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p[key]).toFixed(1)}`).join(' ');
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(max * f));
  const labelIdx = [...new Set([0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * (points.length - 1))))];
  const active = hover === null ? null : points[hover];

  const onMove = (event: React.MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * W;
    const index = Math.round(((px - PAD.left) / innerW) * (points.length - 1));
    setHover(Math.min(points.length - 1, Math.max(0, index)));
  };

  return (
    <div className="relative flex h-full min-h-0 flex-col">
      <div className="mb-1 shrink-0 flex justify-end gap-4 text-sm text-slate-700">
        {SERIES.map((s) => (
          <span key={s.key} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: s.color }} />
            {s.label}
          </span>
        ))}
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Questions and documents per day"
        className="min-h-0 w-full flex-1"
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="#edebe9" />
            <text x={PAD.left - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#616161">
              {t}
            </text>
          </g>
        ))}
        {labelIdx.map((i) => (
          <text key={i} x={x(i)} y={H - 8} textAnchor="middle" fontSize="11" fill="#616161">
            {shortDate(points[i].date)}
          </text>
        ))}
        {SERIES.map((s) => (
          <g key={s.key}>
            <path d={`${path(s.key)} L${x(points.length - 1)},${y(0)} L${x(0)},${y(0)} Z`} fill={s.color} opacity="0.07" />
            <path d={path(s.key)} fill="none" stroke={s.color} strokeWidth="2.5" strokeLinejoin="round" />
          </g>
        ))}
        {hover !== null && active && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + innerH} stroke="#8a8886" strokeDasharray="4 3" />
            {SERIES.map((s) => (
              <circle key={s.key} cx={x(hover)} cy={y(active[s.key])} r="4.5" fill={s.color} stroke="#fff" strokeWidth="2" />
            ))}
          </g>
        )}
      </svg>
      {hover !== null && active && (
        <div
          className="pointer-events-none absolute top-8 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm shadow-lg"
          style={{ left: `${Math.min(Math.max((x(hover) / W) * 100, 12), 80)}%`, transform: 'translateX(-50%)' }}
        >
          <p className="font-semibold text-slate-900">{shortDate(active.date)}</p>
          {SERIES.map((s) => (
            <p key={s.key} className="flex items-center gap-1.5 text-slate-700">
              <span className="h-2 w-2 rounded-full" style={{ background: s.color }} />
              {s.label}: {active[s.key]}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
