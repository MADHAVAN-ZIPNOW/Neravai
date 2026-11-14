const LOOP = '10s';
const STRIKE = '3s';
const GOLD = '#f2c14e';

/** The Supreme Court of India, in outline: a central dome over a pillared portico, two long wings and wide steps. */
export function Court() {
  const columns = Array.from({ length: 8 }, (_, i) => 290 + i * 26);
  const windows = [95, 135, 175, 215, 545, 585, 625, 665];
  return (
    <g opacity="0.1" fill="#ffffff">
      <rect x="378" y="52" width="4" height="26" />
      <path d="M326 146 Q380 62 434 146 Z" />
      <rect x="342" y="144" width="76" height="30" />
      <path d="M268 226 L380 172 L492 226 Z" />
      <rect x="268" y="226" width="224" height="10" />
      {columns.map((x) => <rect key={x} x={x - 6} y="238" width="12" height="102" rx="2" />)}
      <rect x="60" y="254" width="190" height="86" />
      <rect x="510" y="254" width="190" height="86" />
      <rect x="54" y="246" width="202" height="8" />
      <rect x="504" y="246" width="202" height="8" />
      {windows.map((x) => <rect key={x} x={x} y="272" width="18" height="40" rx="9" fill="#0f2a43" />)}
      <rect x="150" y="340" width="460" height="10" />
      <rect x="120" y="350" width="520" height="10" />
      <rect x="90" y="360" width="580" height="10" />
    </g>
  );
}

const SPARKS = Array.from({ length: 16 }, (_, i) => ({
  x: 25 + ((i * 97) % 710),
  size: 1.5 + (i % 3),
  seconds: 7 + (i % 5) * 1.6,
  delay: (i * 0.9) % 7,
}));

/** Small gold sparks that rise slowly and fade. */
export function Sparks() {
  return (
    <g fill={GOLD}>
      {SPARKS.map((spark) => (
        <circle key={spark.x} cx={spark.x} r={spark.size} cy="430" opacity="0">
          <animate attributeName="cy" from="430" to="-10" dur={`${spark.seconds}s`} begin={`${spark.delay}s`} repeatCount="indefinite" />
          <animate attributeName="opacity" values="0;0.8;0.8;0" keyTimes="0;0.15;0.8;1" dur={`${spark.seconds}s`} begin={`${spark.delay}s`} repeatCount="indefinite" />
        </circle>
      ))}
    </g>
  );
}

const LINES = [0, 1, 2, 3, 4, 5];

/** A petition that writes itself line by line and is signed at the end. */
export function Petition() {
  return (
    <g transform="translate(24 150)">
      <rect width="150" height="200" rx="5" fill="#f4efe1" />
      <rect x="35" y="14" width="80" height="6" rx="3" fill="#0f2a43" opacity="0.8" />
      <rect x="50" y="26" width="50" height="4" rx="2" fill="#0f2a43" opacity="0.5" />
      {LINES.map((line) => {
        const start = 0.08 + line * 0.1;
        return (
          <rect key={line} x="16" y={48 + line * 18} height="5" rx="2.5" fill="#46566a" width="0">
            <animate attributeName="width" values={`0;0;${line % 3 === 2 ? 80 : 118};${line % 3 === 2 ? 80 : 118};0`} keyTimes={`0;${start};${start + 0.09};0.93;1`} dur={LOOP} repeatCount="indefinite" />
          </rect>
        );
      })}
      <path d="M18 172 q10 -18 18 0 t18 -4 t20 2" fill="none" stroke="#1f6b4a" strokeWidth="2.5" strokeLinecap="round" pathLength="1" strokeDasharray="1" strokeDashoffset="1">
        <animate attributeName="stroke-dashoffset" values="1;1;0;0;1" keyTimes="0;0.7;0.82;0.93;1" dur={LOOP} repeatCount="indefinite" />
      </path>
      <circle cx="122" cy="168" r="14" fill="none" stroke="#c0392b" strokeWidth="2" opacity="0">
        <animate attributeName="opacity" values="0;0;0.85;0.85;0" keyTimes="0;0.82;0.85;0.93;1" dur={LOOP} repeatCount="indefinite" />
        <animate attributeName="r" values="22;22;14;14;14" keyTimes="0;0.82;0.85;0.93;1" dur={LOOP} repeatCount="indefinite" />
      </circle>
    </g>
  );
}

/** A gavel that strikes its block, with a ripple on every strike. */
export function Gavel() {
  return (
    <g transform="translate(600 300)">
      <ellipse cx="50" cy="66" rx="52" ry="9" fill="#000000" opacity="0.25" />
      <rect x="10" y="48" width="80" height="18" rx="4" fill="#8a5a2b" />
      <rect x="10" y="48" width="80" height="5" rx="2.5" fill="#b07a42" />
      <circle cx="50" cy="48" r="0" fill="none" stroke={GOLD} strokeWidth="2" opacity="0">
        <animate attributeName="r" values="0;0;46;46" keyTimes="0;0.13;0.55;1" dur={STRIKE} repeatCount="indefinite" />
        <animate attributeName="opacity" values="0;0;0.8;0;0" keyTimes="0;0.13;0.2;0.55;1" dur={STRIKE} repeatCount="indefinite" />
      </circle>
      <g>
        <animateTransform attributeName="transform" type="rotate" values="-42 70 20;-42 70 20;0 70 20;0 70 20;-42 70 20" keyTimes="0;0.05;0.13;0.2;1" dur={STRIKE} repeatCount="indefinite" />
        <rect x="-30" y="12" width="104" height="9" rx="4" fill="#b07a42" />
        <rect x="-44" y="-4" width="34" height="42" rx="7" fill="#8a5a2b" />
        <rect x="-44" y="6" width="34" height="5" fill={GOLD} />
        <rect x="-44" y="26" width="34" height="5" fill={GOLD} />
      </g>
    </g>
  );
}
