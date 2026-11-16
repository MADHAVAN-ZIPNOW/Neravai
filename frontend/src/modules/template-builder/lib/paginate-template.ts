import type { BuildSection } from '../types';

/** How a line is laid out on the paper sheet. */
export type BlockKind = 'centered' | 'title' | 'plain' | 'clause' | 'placeholder';

export interface PreviewBlock {
  kind: BlockKind;
  text: string;
  /** True for the rest of a paragraph that carried over from the previous sheet (no first-line indent). */
  continued: boolean;
}

export interface PreviewSheet {
  blocks: PreviewBlock[];
}

// Tuned against the sheet in page-preview.tsx (font = sheet height / 52): about 60 English or 44 Tamil characters
// per line, and 33 lines of text (including the gaps between paragraphs) fill a sheet without overflowing it.
const LINES_PER_SHEET = 33;
const BLOCK_GAP_LINES = 0.6;
const PLACEHOLDER_BOX_LINES = 3;
const MIN_SPLIT_ROOM_LINES = 2;
const CHARS_PER_LINE = 60;
const TAMIL_CHARS_PER_LINE = 44;
const STANDALONE_PLACEHOLDER = /^\{\{[^}]+\}\}$/;
const TAMIL_LETTER = /[஀-௿]/g;
const HEADING_MAX_WORDS = 6;

function charsPerLine(text: string): number {
  const tamilShare = (text.match(TAMIL_LETTER)?.length ?? 0) / Math.max(text.length, 1);
  return tamilShare > 0.3 ? TAMIL_CHARS_PER_LINE : CHARS_PER_LINE;
}

/** A short line written in capitals ("PRAYER", "VERIFICATION", "HUSBAND") is a heading. */
function isHeadingLine(text: string): boolean {
  const letters = [...text].filter((c) => /[A-Za-z]/.test(c));
  const upper = letters.filter((c) => c === c.toUpperCase());
  return letters.length >= 3 && upper.length >= 0.85 * letters.length && text.split(/\s+/).length <= HEADING_MAX_WORDS;
}

function lineKind(sectionId: string, text: string): BlockKind {
  if (sectionId.startsWith('court_heading')) return 'centered';
  if (sectionId.startsWith('petition_title')) return 'title';
  if (STANDALONE_PLACEHOLDER.test(text)) return 'placeholder';
  if (isHeadingLine(text)) return 'centered';
  if (sectionId.startsWith('party_block') || sectionId.endsWith('_details')) return 'plain';
  return 'clause';
}

function blocksOf(section: BuildSection): PreviewBlock[] {
  return section.text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((text) => ({ kind: lineKind(section.section_id, text), text, continued: false }));
}

function linesFor(block: PreviewBlock): number {
  const body = block.kind === 'placeholder' ? PLACEHOLDER_BOX_LINES : Math.max(1, Math.ceil(block.text.length / charsPerLine(block.text)));
  return body + BLOCK_GAP_LINES;
}

function canSplit(block: PreviewBlock): boolean {
  return block.kind === 'clause' || block.kind === 'plain';
}

/** Cuts text at the last space that fits; the head is never empty. */
function splitText(text: string, maxChars: number): [string, string] {
  const cut = text.lastIndexOf(' ', maxChars);
  const at = cut > 0 ? cut : Math.max(1, maxChars);
  return [text.slice(0, at).trim(), text.slice(at).trim()];
}

/**
 * Lays the template's sections out on A4-like sheets, in order. Line counts are estimates (the real DOCX is laid out
 * by Word), so this is a preview of structure and wording, not an exact copy of the final pages.
 */
export function paginateSections(sections: BuildSection[]): PreviewSheet[] {
  const sheets: PreviewSheet[] = [];
  let current: PreviewBlock[] = [];
  let used = 0;

  const startNewSheet = () => {
    if (current.length > 0) sheets.push({ blocks: current });
    current = [];
    used = 0;
  };
  const place = (block: PreviewBlock) => {
    current.push(block);
    used += linesFor(block);
  };

  for (const section of sections) {
    for (const block of blocksOf(section)) {
      let pending: PreviewBlock | null = block;
      while (pending) {
        if (used + linesFor(pending) <= LINES_PER_SHEET) {
          place(pending);
          pending = null;
          continue;
        }
        const room = LINES_PER_SHEET - used - BLOCK_GAP_LINES;
        if (canSplit(pending) && room >= MIN_SPLIT_ROOM_LINES) {
          const [head, tail] = splitText(pending.text, Math.floor(room * charsPerLine(pending.text)));
          place({ ...pending, text: head });
          pending = tail ? { ...pending, text: tail, continued: true } : null;
          startNewSheet();
        } else if (used > 0) {
          startNewSheet();
        } else {
          place(pending);
          pending = null;
          startNewSheet();
        }
      }
    }
  }
  startNewSheet();
  return sheets;
}
