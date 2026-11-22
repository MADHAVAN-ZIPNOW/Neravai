import type { ReactNode } from 'react';

/** Small white line glyphs (Fluent style) shown inside each page's coloured tile in the command bar. */
function Glyph({ children }: { children: ReactNode }) {
  return (
    <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"
      strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

export const OverviewGlyph = () => <Glyph><rect x="2" y="2" width="5" height="5" rx="1" /><rect x="9" y="2" width="5" height="5" rx="1" /><rect x="2" y="9" width="5" height="5" rx="1" /><rect x="9" y="9" width="5" height="5" rx="1" /></Glyph>;
export const DocumentGlyph = () => <Glyph><path d="M4 1.5h5l3 3v10H4z" /><path d="M9 1.5v3h3M6 8h4M6 11h4" /></Glyph>;
export const PipelineGlyph = () => <Glyph><circle cx="3" cy="8" r="1.6" /><circle cx="13" cy="4" r="1.6" /><circle cx="13" cy="12" r="1.6" /><path d="M4.6 8h3l3-4h.8M7.6 8l3 4h.8" /></Glyph>;
export const ScanGlyph = () => <Glyph><path d="M2 5V2h3M11 2h3v3M14 11v3h-3M5 14H2v-3M5 8h6" /></Glyph>;
export const WarningGlyph = () => <Glyph><path d="M8 2 1.5 13.5h13z" /><path d="M8 6.5v3.5M8 12h0" /></Glyph>;
export const DatabaseGlyph = () => <Glyph><ellipse cx="8" cy="3.5" rx="5" ry="2" /><path d="M3 3.5v9c0 1.1 2.2 2 5 2s5-.9 5-2v-9M3 8c0 1.1 2.2 2 5 2s5-.9 5-2" /></Glyph>;
export const QueueGlyph = () => <Glyph><path d="M5 4h9M5 8h9M5 12h9M2 4h0M2 8h0M2 12h0" /></Glyph>;
export const ImageGlyph = () => <Glyph><rect x="1.5" y="2.5" width="13" height="11" rx="1.5" /><circle cx="5.5" cy="6.5" r="1.3" /><path d="m2 12 4-4 3 3 2-2 3.5 3.5" /></Glyph>;
export const QualityGlyph = () => <Glyph><path d="m3 8.5 3 3 7-7" /></Glyph>;
export const ArchiveGlyph = () => <Glyph><rect x="1.5" y="2.5" width="13" height="3.5" rx="1" /><path d="M2.5 6v7.5h11V6M6.5 9h3" /></Glyph>;
export const UploadGlyph = () => <Glyph><path d="M8 11V2.5M4.5 6 8 2.5 11.5 6M2.5 13.5h11" /></Glyph>;
export const SparkleGlyph = () => <Glyph><path d="M8 1.5 9.4 6.6 14.5 8 9.4 9.4 8 14.5 6.6 9.4 1.5 8 6.6 6.6z" /></Glyph>;
