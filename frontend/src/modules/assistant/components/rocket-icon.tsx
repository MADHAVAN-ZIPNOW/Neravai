/** The ELVARN rocket icon (outline + flame). Colours come from the .rocket-send styles in index.css. */
export function RocketIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 2.4c3.1 2 4.6 5.6 4.6 9.6l-1.9 3.6H9.3L7.4 12c0-4 1.5-7.6 4.6-9.6z" />
      <circle cx="12" cy="9.2" r="1.7" />
      <path d="M7.5 12.2L4.4 14.9l1 3.2 3.2-1.6M16.5 12.2l3.1 2.7-1 3.2-3.2-1.6" />
      <path className="flame" d="M10.4 18.6c.4 1.7.9 2.9 1.6 3.9.7-1 1.2-2.2 1.6-3.9" />
    </svg>
  );
}
