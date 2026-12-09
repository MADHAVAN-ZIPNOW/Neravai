import type { ReactNode } from 'react';

/** Colour icons in the Microsoft Fluent style: a soft tinted shape with a darker outline and accent, each module its own colour. */
function Icon({ children }: { children: ReactNode }) {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

const PAGE = 'M11.5 2.5H6A1.5 1.5 0 0 0 4.5 4v12A1.5 1.5 0 0 0 6 17.5h8a1.5 1.5 0 0 0 1.5-1.5V6.5z';

/** Ingestion: a blue document with an upload arrow. */
export function IngestIcon() {
  return (
    <Icon>
      <path d={PAGE} fill="#deecf9" stroke="#0f6cbd" />
      <path d="M11.5 2.5v4h4" stroke="#0f6cbd" />
      <path d="M10 14.5v-5M7.75 11.5 10 9.25l2.25 2.25" stroke="#0078d4" strokeWidth="1.7" />
    </Icon>
  );
}

/** Template Builder: a purple document with an orange pencil. */
export function TemplateIcon() {
  return (
    <Icon>
      <path d="M9 17.5H6A1.5 1.5 0 0 1 4.5 16V4A1.5 1.5 0 0 1 6 2.5h5.5l4 4V9" fill="#efe6fa" stroke="#7b4fb8" />
      <path d="M11.5 2.5v4h4M7.5 9.5h4M7.5 12.5h2" stroke="#7b4fb8" />
      <path d="m14.75 10.75 1.5 1.5-4.5 4.5-2 .5.5-2z" fill="#ffd8b0" stroke="#ca5010" />
    </Icon>
  );
}

/** Lawyer AI Chat: a blue and a teal speech bubble. */
export function ChatIcon() {
  return (
    <Icon>
      <path d="M14 7h.5A2.5 2.5 0 0 1 17 9.5v3a2.5 2.5 0 0 1-2.5 2.5H14v2l-2.5-2H9.5A2.5 2.5 0 0 1 7 13.5" fill="#d6f3f1" stroke="#038387" />
      <path d="M3 5.5A2.5 2.5 0 0 1 5.5 3h6A2.5 2.5 0 0 1 14 5.5v3A2.5 2.5 0 0 1 11.5 11H8l-3 2.5V11h-.5A1.5 1.5 0 0 1 3 9.5z" fill="#deecf9" stroke="#0f6cbd" />
    </Icon>
  );
}

/** Generated Petitions: a green document with text lines. */
export function PetitionsIcon() {
  return (
    <Icon>
      <path d={PAGE} fill="#dff6dd" stroke="#107c10" />
      <path d="M11.5 2.5v4h4M7.5 10h5M7.5 12.5h5M7.5 15h3" stroke="#107c10" />
    </Icon>
  );
}

/** Usage Dashboard: blue bars over an orange trend line. */
export function UsageIcon() {
  return (
    <Icon>
      <rect x="3.5" y="10" width="3" height="6.5" rx="0.8" fill="#deecf9" stroke="#0f6cbd" />
      <rect x="8.5" y="6.5" width="3" height="10" rx="0.8" fill="#deecf9" stroke="#0f6cbd" />
      <rect x="13.5" y="3.5" width="3" height="13" rx="0.8" fill="#d6f3f1" stroke="#038387" />
      <path d="m3.5 6.5 4-2.5 4 1.5 5-3" stroke="#ca5010" strokeWidth="1.6" />
    </Icon>
  );
}
