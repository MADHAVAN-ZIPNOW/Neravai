/**
 * The four-square logo, used in every logo area (sidebar, chat header, avatar, start screen, browser tab).
 * NOTE: this is Microsoft's trademark, used here at the owner's request (2026-11-21). To change the app's logo everywhere, change only this
 * file and public/favicon.svg.
 */
const SQUARES = [
  { color: '#f25022', place: 'left-0 top-0' },
  { color: '#7fba00', place: 'right-0 top-0' },
  { color: '#ffb900', place: 'bottom-0 right-0' },
  { color: '#00a4ef', place: 'bottom-0 left-0' },
];

export function MsLogo({ size = 20 }: { size?: number }) {
  const gap = Math.max(1, Math.round(size * 0.08));
  const square = (size - gap) / 2;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden className="shrink-0">
      <rect x="0" y="0" width={square} height={square} fill="#f25022" />
      <rect x={square + gap} y="0" width={square} height={square} fill="#7fba00" />
      <rect x="0" y={square + gap} width={square} height={square} fill="#00a4ef" />
      <rect x={square + gap} y={square + gap} width={square} height={square} fill="#ffb900" />
    </svg>
  );
}

/** The logo in a white round badge, as the chat avatar and on the start screen. */
export function MsBadge({ size = 32 }: { size?: number }) {
  return (
    <span className="flex shrink-0 items-center justify-center rounded-full border border-[#e1dfdd] bg-white shadow-sm" style={{ width: size, height: size }}>
      <MsLogo size={Math.round(size * 0.5)} />
    </span>
  );
}

/** The four squares lighting up in turn while an answer is being prepared. */
export function WorkingMark({ size = 26 }: { size?: number }) {
  return (
    <span className="relative inline-block shrink-0" style={{ width: size, height: size }} aria-hidden>
      {SQUARES.map((square, index) => (
        <span
          key={square.color}
          className={`fluent-tile absolute ${square.place}`}
          style={{ background: square.color, width: size * 0.46, height: size * 0.46, animationDelay: `${index * 0.25}s` }}
        />
      ))}
    </span>
  );
}
