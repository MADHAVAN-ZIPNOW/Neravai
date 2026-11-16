/** The ELVARN microphone, drawn in the logo colours (turns white while recording, see .mic-orb.on). */
export function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <defs>
        <linearGradient id="mic-logo" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7a2fd0" />
          <stop offset="0.55" stopColor="#d0338f" />
          <stop offset="1" stopColor="#ff8a3d" />
        </linearGradient>
      </defs>
      <g stroke="url(#mic-logo)">
        <rect x="9" y="3" width="6" height="11" rx="3" />
        <path d="M5.5 11a6.5 6.5 0 0013 0M12 17.5V21M8.5 21h7" />
      </g>
    </svg>
  );
}
