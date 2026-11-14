import { useLayoutEffect, useRef, useState } from 'react';
import { useElementSize } from '../../../hooks/use-element-size';
import { compactLines, splitAfterWords } from './chunk-overlap';

// Largest first. Text shrinks, and flows into a second column when the box is wide enough, until it fits whole.
// If even the smallest readable size overflows, it stays at a comfortable size and the box scrolls.
const FONT_SIZES_PX = [15, 14, 13, 12];
const SCROLLING_SIZE_PX = 14;
const LINE_HEIGHT = 1.45;
const MIN_WIDTH_FOR_TWO_COLUMNS_PX = 560;
const COLUMN_GAP_PX = 24;

interface Fit {
  size: number;
  columns: number;
}

const FALLBACK: Fit = { size: SCROLLING_SIZE_PX, columns: 1 };

interface FitTextProps {
  text: string;
  /** Leading words to highlight (the overlap with the previous chunk). */
  highlightWords?: number;
}

export function FitText({ text, highlightWords = 0 }: FitTextProps) {
  const area = useElementSize<HTMLDivElement>();
  const inner = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState<Fit | null>({ size: FONT_SIZES_PX[0], columns: 1 });
  const display = compactLines(text);
  const [head, tail] = splitAfterWords(display, highlightWords);

  useLayoutEffect(() => {
    const element = inner.current;
    if (!element || area.height === 0 || area.width === 0) return;
    element.style.height = `${area.height}px`;
    const columnOptions = area.width >= MIN_WIDTH_FOR_TWO_COLUMNS_PX ? [1, 2] : [1];
    let best: Fit | null = null;
    for (const size of FONT_SIZES_PX) {
      for (const columns of columnOptions) {
        element.style.fontSize = `${size}px`;
        element.style.columnCount = String(columns);
        // Overflow shows up as extra height (one column) or extra columns to the right (several).
        if (element.scrollHeight <= element.clientHeight + 1 && element.scrollWidth <= element.clientWidth + 1) {
          best = { size, columns };
          break;
        }
      }
      if (best) break;
    }
    const final = best ?? FALLBACK;
    element.style.fontSize = `${final.size}px`;
    element.style.columnCount = String(final.columns);
    setFit(best);
  }, [display, area.width, area.height]);

  const scrolls = fit === null;
  const current = fit ?? FALLBACK;
  return (
    <div ref={area.ref} className="h-full min-h-0 overflow-hidden">
      <div
        ref={inner}
        tabIndex={scrolls ? 0 : undefined}
        aria-label={scrolls ? 'Full text (scrollable)' : undefined}
        className={`whitespace-pre-line break-words text-slate-800 ${scrolls ? 'overflow-y-auto pr-2' : 'overflow-hidden'}`}
        style={{ fontSize: current.size, lineHeight: LINE_HEIGHT, columnCount: current.columns, columnGap: COLUMN_GAP_PX, columnFill: 'auto' }}
      >
        {head && <mark className="rounded bg-amber-200 px-0.5 text-slate-900">{head}</mark>}
        {tail}
      </div>
    </div>
  );
}
