const IVORY = '#fbf5e6';
const EDGE = '#d6c9aa';
const FOLD = '#b6a57d';
const GOLD = 'url(#ladyGold)';

/** Where her raised hand holds the scales (statue coordinates; law-scene.tsx hangs the scales from here). */
export const SCALES_HAND = { x: 30, y: 48 };

/** A tapered limb: an outline stroke under an ivory stroke. */
function Limb({ d }: { d: string }) {
  return (
    <>
      <path d={d} fill="none" stroke={EDGE} strokeWidth="13" strokeLinecap="round" />
      <path d={d} fill="none" stroke={IVORY} strokeWidth="10.5" strokeLinecap="round" />
    </>
  );
}

function Sword() {
  return (
    <g transform="translate(146 230) rotate(22.3)">
      <path d="M-3.5 12 H3.5 L2 132 L0 142 L-2 132 Z" fill={GOLD} stroke="#a97c22" strokeWidth="0.6" />
      <rect x="-0.6" y="14" width="1.2" height="112" fill="#ffffff" opacity="0.6" />
      <rect x="-16" y="7" width="32" height="5" rx="2.5" fill={GOLD} />
      <rect x="-2.5" y="-10" width="5" height="18" fill="#c8962e" />
      <circle cx="0" cy="-13" r="4" fill={GOLD} />
    </g>
  );
}

function Gown() {
  return (
    <>
      <path d="M96 106 C88 140 96 175 84 215 C76 250 66 300 58 344 Q122 356 198 344 C192 300 178 250 170 210 C164 170 152 140 142 108 Q118 98 96 106 Z" fill="url(#ladyIvory)" stroke={EDGE} strokeWidth="1" />
      <g fill="none" stroke={FOLD} strokeWidth="1.6" opacity="0.85">
        <path d="M104 150 C100 200 92 260 80 340 M120 160 C118 210 112 270 108 346 M136 168 C140 220 146 280 162 344" />
        <path d="M92 218 C110 228 130 225 152 216 M96 262 C112 278 132 274 164 264 M150 300 C156 318 164 330 178 340" />
      </g>
      <g fill="none" stroke="#ffffff" strokeWidth="2.6" opacity="0.8" strokeLinecap="round">
        <path d="M112 150 C109 200 104 260 94 330 M146 178 C150 228 156 282 172 334 M80 230 C76 270 70 300 66 330" />
      </g>
      <path d="M100 108 C118 140 140 176 166 214" fill="none" stroke={GOLD} strokeWidth="8" strokeLinecap="round" />
      <path d="M96 206 C115 215 140 215 168 205" fill="none" stroke={GOLD} strokeWidth="4.5" strokeLinecap="round" />
      <path d="M163 208 q6 14 -2 30" fill="none" stroke={GOLD} strokeWidth="3" strokeLinecap="round" />
    </>
  );
}

function Head() {
  return (
    <>
      <path d="M113 88 L113 106 Q120 110 127 106 L127 88 Z" fill="#f4ecd8" />
      <path d="M105 70 C98 90 104 104 100 116 C110 104 112 86 108 74 Z" fill="#ddd0b0" />
      <ellipse cx="120" cy="72" rx="14.5" ry="17.5" fill={IVORY} stroke="#d9cdb0" strokeWidth="0.8" />
      <path d="M105 70 C102 52 112 46 121 46 C132 46 140 54 135 72 C133 60 128 56 120 56 C112 56 107 60 105 70 Z" fill="#ddd0b0" />
      <ellipse cx="121" cy="42" rx="8" ry="6" fill="#ddd0b0" />
      <path d="M105 66 Q120 70 136 65 L136 73 Q120 78 105 74 Z" fill="#d8c9a3" stroke="#b9a77a" strokeWidth="0.8" />
      <path d="M136 68 Q152 64 154 82 Q146 74 138 74 Z" fill="#d8c9a3" stroke="#b9a77a" strokeWidth="0.8" />
      <path d="M115 83 Q120 85 125 83" stroke="#b39e78" strokeWidth="1.4" fill="none" strokeLinecap="round" />
      <path d="M120 71 L118.5 79 L121.5 79" stroke="#c9b894" strokeWidth="1.2" fill="none" />
    </>
  );
}

/** A blindfolded Lady Justice statue in ivory and gold, on a white plinth: sword in the lowered hand, scales raised. */
export function LadyJustice() {
  return (
    <g>
      <defs>
        <linearGradient id="ladyIvory" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#fffdf6" />
          <stop offset="0.55" stopColor="#efe6d0" />
          <stop offset="1" stopColor="#c9bb99" />
        </linearGradient>
        <linearGradient id="ladyGold" x1="0" x2="1" y1="0" y2="1">
          <stop offset="0" stopColor="#fbe08a" />
          <stop offset="1" stopColor="#bf8f2c" />
        </linearGradient>
      </defs>
      <ellipse cx="130" cy="372" rx="92" ry="8" fill="#000000" opacity="0.3" />
      <path d="M62 350 L190 350 L206 340 L78 340 Z" fill="#fffdf6" stroke="#e2d9c2" strokeWidth="0.8" />
      <rect x="62" y="350" width="128" height="24" fill="url(#ladyIvory)" />
      <path d="M190 350 L206 340 L206 364 L190 374 Z" fill="#cfc3a4" />
      <Gown />
      <path d="M98 108 C84 118 80 142 84 164 C92 142 100 128 110 120 Z" fill="url(#ladyIvory)" stroke="#cdbf9f" strokeWidth="1" />
      <Limb d="M142 110 Q160 130 157 170 Q155 200 147 224" />
      <path d="M148 133 l12 4" stroke={GOLD} strokeWidth="5" strokeLinecap="round" />
      <Sword />
      <circle cx="146" cy="228" r="6.5" fill={IVORY} stroke={EDGE} strokeWidth="0.8" />
      <Limb d="M99 110 Q76 108 64 92 Q50 76 30 50" />
      <path d="M82 103 l8 9" stroke={GOLD} strokeWidth="5" strokeLinecap="round" />
      <circle cx={SCALES_HAND.x} cy={SCALES_HAND.y} r="6.5" fill={IVORY} stroke={EDGE} strokeWidth="0.8" />
      <Head />
    </g>
  );
}
