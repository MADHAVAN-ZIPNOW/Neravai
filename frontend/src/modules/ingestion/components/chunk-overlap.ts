// Real overlaps are sentence-sized (tens of words); shorter matches are coincidence, not overlap.
const MIN_OVERLAP_WORDS = 5;

function wordsOf(text: string): string[] {
  return text.split(/\s+/).filter(Boolean);
}

/** How many words at the start of `current` repeat the end of `previous` (0 when there is no real overlap). */
export function overlapWordCount(previous: string, current: string): number {
  const before = wordsOf(previous);
  const after = wordsOf(current);
  for (let count = Math.min(before.length, after.length); count >= MIN_OVERLAP_WORDS; count--) {
    if (before.slice(before.length - count).join(' ') === after.slice(0, count).join(' ')) return count;
  }
  return 0;
}

/** Splits text after its first `wordCount` words, keeping the original spacing on both sides. */
export function splitAfterWords(text: string, wordCount: number): [string, string] {
  if (wordCount <= 0) return ['', text];
  let seen = 0;
  for (const match of text.matchAll(/\S+/g)) {
    seen += 1;
    if (seen === wordCount) {
      const end = (match.index ?? 0) + match[0].length;
      return [text.slice(0, end), text.slice(end)];
    }
  }
  return [text, ''];
}

/** Blank lines between extracted lines waste half the screen; show one line per line. */
export function compactLines(text: string): string {
  return text.replace(/\n\s*\n+/g, '\n').trim();
}
