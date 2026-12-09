import type { KpiKey } from '../types';

/** A small, lively chart for each KPI (its own shape and colours), drawn from the real series. */
const LOOK: Record<KpiKey, { a: string; b: string }> = {
  questions: { a: '#22d3ee', b: '#2563eb' },
  petitions: { a: '#5eead4', b: '#059669' },
  voice: { a: '#f0abfc', b: '#7c3aed' },
  documents: { a: '#fde047', b: '#ea580c' },
};
const W = 160;
const H = 56;

export function KpiChart({ kind, values }: { kind: KpiKey; values: number[] }) {
  const look = LOOK[kind];
  const data = (values.length ? values : [0]).slice(-14);
  const max = Math.max(...data, 1);
  const flat = data.every((v) => v === 0);
  const gid = `kc-${kind}`;
  const n = data.length;
  const step = W / n;
  const defs = (
    <defs>
      <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={look.a} /><stop offset="1" stopColor={look.b} /></linearGradient>
    </defs>
  );

  if (kind === 'voice') {   // an equalizer: bars grow from the middle
    return (
      <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full" preserveAspectRatio="none" aria-hidden="true">
        {defs}
        {data.map((v, i) => {
          const h = flat ? 4 : Math.max(4, (v / max) * (H - 4));
          return <rect key={i} x={i * step + step * 0.2} y={(H - h) / 2} width={step * 0.6} height={h} rx={step * 0.3} fill={`url(#${gid})`} opacity={flat ? 0.35 : 1} />;
        })}
      </svg>
    );
  }
  if (kind === 'documents') {   // a stack of dots per bucket, like a tally
    return (
      <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full" preserveAspectRatio="none" aria-hidden="true">
        {defs}
        {data.map((v, i) => {
          const dots = flat ? 1 : Math.max(1, Math.round((v / max) * 5));
          return Array.from({ length: dots }, (_, d) => (
            <circle key={`${i}-${d}`} cx={i * step + step / 2} cy={H - 5 - d * 10} r={Math.min(4, step * 0.34)} fill={`url(#${gid})`} opacity={flat ? 0.3 : 1} />
          ));
        })}
      </svg>
    );
  }
  if (kind === 'petitions') {   // a smooth glowing area
    const pts = data.map((v, i) => [(i / Math.max(n - 1, 1)) * W, H - 6 - (flat ? 0 : (v / max) * (H - 14))] as const);
    const line = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
    return (
      <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full" preserveAspectRatio="none" aria-hidden="true">
        {defs}
        <path d={`${line} L${W},${H} L0,${H} Z`} fill={`url(#${gid})`} opacity="0.35" />
        <path d={line} fill="none" stroke={look.a} strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        {pts.map(([x, y], i) => i === n - 1 && <circle key="end" cx={x} cy={y} r="3.4" fill="#fff" stroke={look.a} strokeWidth="2" vectorEffect="non-scaling-stroke" />)}
      </svg>
    );
  }
  return (   // questions: rounded gradient bars
    <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full" preserveAspectRatio="none" aria-hidden="true">
      {defs}
      {data.map((v, i) => {
        const h = flat ? 3 : Math.max(3, (v / max) * (H - 4));
        return <rect key={i} x={i * step + step * 0.15} y={H - h} width={step * 0.7} height={h} rx={step * 0.25} fill={`url(#${gid})`} opacity={flat ? 0.35 : 1} />;
      })}
    </svg>
  );
}
