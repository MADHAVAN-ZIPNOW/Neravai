import { LadyJustice, SCALES_HAND } from './lady-justice';
import { Court, Gavel, Petition, Sparks } from './scene-extras';

const BEAM_SECONDS = '6s';
const SWING_DEGREES = 5;
const HALF_BEAM = 34;
const BEAM_Y = SCALES_HAND.y - 6;
const PIVOT = { x: SCALES_HAND.x, y: BEAM_Y };
const PANS = [SCALES_HAND.x - HALF_BEAM, SCALES_HAND.x + HALF_BEAM];
const STRING = 40;
const BOWL = 26;
const EASING = { calcMode: 'spline', keySplines: '0.45 0 0.55 1;0.45 0 0.55 1' } as const;
const GOLD = '#f2c14e';

/** Rotation values that swing back and forth around one point. */
function swing(from: number, around: { x: number; y: number }): string {
  return `${from} ${around.x} ${around.y};${-from} ${around.x} ${around.y};${from} ${around.x} ${around.y}`;
}

/** A pan turns against the beam, so it always hangs straight. */
function Pan({ x }: { x: number }) {
  const top = { x, y: BEAM_Y + 2 };
  const bottom = top.y + STRING;
  return (
    <g>
      <animateTransform attributeName="transform" type="rotate" values={swing(SWING_DEGREES, top)} dur={BEAM_SECONDS} repeatCount="indefinite" {...EASING} />
      <path d={`M${x} ${top.y} L${x - 20} ${bottom} M${x} ${top.y} L${x + 20} ${bottom}`} stroke={GOLD} strokeWidth="1.2" />
      <path d={`M${x - BOWL} ${bottom} H${x + BOWL} Q${x + BOWL - 4} ${bottom + 18} ${x} ${bottom + 18} Q${x - BOWL + 4} ${bottom + 18} ${x - BOWL} ${bottom} Z`} fill={GOLD} />
    </g>
  );
}

function Scales() {
  return (
    <g transform="translate(262 16)">
      <circle cx="128" cy="190" r="170" fill="#ffffff" opacity="0.05" />
      <circle cx="128" cy="190" r="118" fill="#ffffff" opacity="0.06" />
      <LadyJustice />
      <g>
        <animateTransform attributeName="transform" type="rotate" values={swing(-SWING_DEGREES, PIVOT)} dur={BEAM_SECONDS} repeatCount="indefinite" {...EASING} />
        <rect x={PANS[0] - 10} y={BEAM_Y - 2} width={HALF_BEAM * 2 + 20} height="4.5" rx="2.2" fill={GOLD} />
        {PANS.map((x) => <Pan key={x} x={x} />)}
      </g>
      <circle cx={PIVOT.x} cy={BEAM_Y} r="4.5" fill="#e8a33d" />
    </g>
  );
}

/** The whole animated scene, drawn in SVG (sharp at any size, tiny to load). */
export function LawScene() {

  return (
    <svg viewBox="0 0 760 420" role="img" aria-label="Animated scales of justice, a petition being written and signed, and a gavel" className="h-full max-h-[28rem] w-full">
      <Court />
      <Sparks />
      <Scales />
      <Petition />
      <Gavel />
      <g transform="translate(60 410)">
        <rect x="170" width="100" height="6" fill="#ff9933" />
        <rect x="270" width="100" height="6" fill="#ffffff" />
        <rect x="370" width="100" height="6" fill="#138808" />
      </g>
    </svg>
  );
}
