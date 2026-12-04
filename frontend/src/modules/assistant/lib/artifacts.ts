/**
 * What Claude makes in the chat (a page, tool, code, diagram, chart, slides, document or email) arrives inside the normal reply text as ONE fenced block:
 *
 *   ```artifact page "Tip calculator"
 *   ...the content...
 *   ```
 *
 * so it is saved, searched, reopened and shared with the conversation like any other reply (no table, no endpoint). This file holds the pure parts: reading the
 * opening line, the document a page runs in (a sandbox with its own content-security policy), slides, emails and file names. Nothing here touches the page.
 */

export type ArtifactKind = 'page' | 'tool' | 'app' | 'code' | 'diagram' | 'chart' | 'slides' | 'document' | 'email';

export interface ArtifactInfo {
  kind: ArtifactKind;
  title: string;
  lang: string;
}

const OPENING = /^artifact\s+(page|tool|app|code|diagram|chart|slides|document|email)(?:\s+"([^"\n]{0,120})")?(?:\s+([A-Za-z0-9_+#.-]{1,20}))?\s*$/i;

/** The text after the three backticks, when it is an artifact; null for any other fenced block (shown as plain code). */
export function parseArtifactInfo(info: string): ArtifactInfo | null {
  const found = OPENING.exec(info.trim());
  return found ? { kind: found[1].toLowerCase() as ArtifactKind, title: (found[2] ?? '').trim(), lang: (found[3] ?? '').toLowerCase() } : null;
}

/** A page, tool or prototype runs as a web page; a diagram or chart is a still SVG picture that never runs script. */
export const runsScript = (kind: ArtifactKind) => kind === 'page' || kind === 'tool' || kind === 'app';
export const isPicture = (kind: ArtifactKind) => kind === 'diagram' || kind === 'chart';

/** Larger than this is not put in a preview frame (the code, Copy and Download still work). */
export const MAX_PREVIEW_CHARS = 200_000;

// The policy is the first thing in the document, so it covers everything after it. A page may run its own inline script and style and show data: images, but
// it can load nothing, connect to nothing, submit nothing and open nothing (no CDN, no fetch, no form post, no frame).
const PAGE_POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data:; "
  + "connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'";
const PICTURE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'";

/** The SVG of a diagram or chart, or null when the text holds none. */
export function svgOf(body: string): string | null {
  return /<svg[\s>][\s\S]*<\/svg>/i.exec(body)?.[0] ?? null;
}

/**
 * The document to put in `<iframe sandbox srcDoc>`. The frame itself must have `sandbox="allow-scripts"` (a page) or `sandbox=""` (a picture), and never
 * `allow-same-origin`: the page then has an opaque origin and cannot read the app's storage, its login or its API. Null: nothing to show as a preview.
 */
export function sandboxDocument(kind: ArtifactKind, body: string): string | null {
  if (isPicture(kind)) {
    const svg = svgOf(body);
    return svg === null ? null : `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${PICTURE_POLICY}">`
      + `<style>html,body{margin:0;background:#fff}svg{display:block;max-width:100%;height:auto;margin:auto}</style></head><body>${svg}</body></html>`;
  }
  if (!runsScript(kind)) return null;
  return `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${PAGE_POLICY}">${body}`;
}

// ---- slides (the same Markdown the server turns into a .pptx) ------------------------------------------------------------------------------

export interface SlideLine {
  level: number;
  text: string;
  bullet: boolean;
}
export interface Slide {
  title: string;
  lines: SlideLine[];
}

const plain = (line: string) => line.replace(/\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|`([^`]+)`/g, (_m, a, b, c) => a ?? b ?? c).trim().slice(0, 600);

export function parseSlides(body: string): Slide[] {
  const slides: Slide[] = [];
  for (const chunk of body.replace(/\r/g, '').split(/^\s*-{3,}\s*$/m)) {
    const slide: Slide = { title: '', lines: [] };
    for (const raw of chunk.split('\n')) {
      if (!raw.trim()) continue;
      const heading = /^\s*#{1,6}\s+(.*)$/.exec(raw);
      const bullet = /^(\s*)[-*•]\s+(.*)$/.exec(raw);
      const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(raw);
      if (heading && !slide.title) slide.title = plain(heading[1]);
      else if (bullet) slide.lines.push({ level: Math.min(Math.floor(bullet[1].length / 2), 2), text: plain(bullet[2]), bullet: true });
      else if (numbered) slide.lines.push({ level: 0, text: plain(numbered[1]), bullet: true });
      else if (!slide.title && slide.lines.length === 0) slide.title = plain(raw.replace(/^[#\s]+/, ''));
      else if (!/^\s*notes?:/i.test(raw)) slide.lines.push({ level: 0, text: plain(raw), bullet: false });
    }
    slide.lines = slide.lines.filter((line) => line.text).slice(0, 14);
    if (slide.title || slide.lines.length > 0) slides.push(slide);
  }
  return slides.slice(0, 60);
}

// ---- email -----------------------------------------------------------------------------------------------------------------------------------

export function parseEmail(body: string): { subject: string; message: string } {
  const lines = body.replace(/\r/g, '').split('\n');
  const first = lines.findIndex((line) => line.trim() !== '');
  const subject = first >= 0 ? /^\s*subject:\s*(.*)$/i.exec(lines[first]) : null;
  if (!subject) return { subject: '', message: body.trim() };
  return { subject: subject[1].trim(), message: lines.slice(first + 1).join('\n').trim() };
}

/** A draft in the user's own mail app: the app only opens it, the user reads it and decides. Null when it is too long for a link. */
export function mailtoHref(subject: string, message: string): string | null {
  const href = `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(message)}`;
  return href.length <= 1900 ? href : null;
}

// ---- downloads ---------------------------------------------------------------------------------------------------------------------------------

const EXTENSIONS: Record<string, string> = {
  python: 'py', py: 'py', javascript: 'js', js: 'js', typescript: 'ts', ts: 'ts', tsx: 'tsx', jsx: 'jsx', java: 'java', csharp: 'cs', 'c#': 'cs', cpp: 'cpp', 'c++': 'cpp',
  c: 'c', go: 'go', rust: 'rs', sql: 'sql', html: 'html', css: 'css', bash: 'sh', sh: 'sh', shell: 'sh', json: 'json', yaml: 'yml', yml: 'yml', php: 'php',
  ruby: 'rb', kotlin: 'kt', swift: 'swift', markdown: 'md', xml: 'xml',
};

/** A file name made only of letters, digits and dashes (the title is never used as typed), with the extension of what it holds. */
export function downloadName(info: ArtifactInfo, extension?: string): string {
  const stem = info.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 50) || 'lawyer-ai-' + info.kind;
  const ext = extension ?? (runsScript(info.kind) ? 'html' : isPicture(info.kind) ? 'svg' : info.kind === 'code' ? EXTENSIONS[info.lang] ?? 'txt' : 'txt');
  return `${stem}.${ext}`;
}
