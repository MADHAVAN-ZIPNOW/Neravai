/** The ELVARN upload icon: a page, an arrow that lifts on hover and two sparks, drawn in the logo colours. */
export function AttachIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <defs>
        <linearGradient id="attach-logo" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7a2fd0" />
          <stop offset="0.55" stopColor="#d0338f" />
          <stop offset="1" stopColor="#ff8a3d" />
        </linearGradient>
      </defs>
      <g stroke="url(#attach-logo)">
        <path d="M6.4 10.8h6.4l3.8 3.8v5.7a1.4 1.4 0 01-1.4 1.4H6.4A1.4 1.4 0 015 20.3V12.2a1.4 1.4 0 011.4-1.4z" />
        <path d="M12.8 10.8v3.8h3.8" />
        <path className="arrow" d="M10.7 17.2V4.6M10.7 4.6L8 7.3M10.7 4.6l2.7 2.7" />
        <path className="spark" d="M18.8 3.2v3M17.3 4.7h3" />
        <path className="spark s2" d="M4.5 3.6v2.2M3.4 4.7h2.2" />
      </g>
    </svg>
  );
}
