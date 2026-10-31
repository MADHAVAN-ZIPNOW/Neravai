import { useElementSize } from '../hooks/use-element-size';
import { usePaging } from '../hooks/use-paging';
import { PagerBar } from './pager';

// Deliberately generous glyph width (Tamil is wider than Latin) and a safety factor, so a page never overflows.
const CHAR_WIDTH = 9;
const LINE_HEIGHT = 22;
const SAFETY_FACTOR = 0.7;

function splitText(text: string, capacity: number): string[] {
  const pages: string[] = [];
  let rest = text.trim();
  while (rest.length > capacity) {
    let cut = rest.lastIndexOf(' ', capacity);
    if (cut < capacity * 0.5) cut = capacity;
    pages.push(rest.slice(0, cut));
    rest = rest.slice(cut).trimStart();
  }
  pages.push(rest);
  return pages;
}

/** Shows long text in pages sized from the available area, instead of a scrollbar. */
export function TextPager({ text }: { text: string }) {
  const area = useElementSize<HTMLDivElement>();
  const capacity = Math.floor(Math.floor(area.width / CHAR_WIDTH) * Math.floor(area.height / LINE_HEIGHT) * SAFETY_FACTOR);
  const pages = capacity > 0 ? splitText(text, capacity) : [''];
  const paging = usePaging(pages.length, 1);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden">
        <p className="whitespace-pre-wrap break-words text-sm leading-[22px] text-slate-800">{pages[paging.page - 1]}</p>
      </div>
      {pages.length > 1 && <PagerBar page={paging.page} pageCount={pages.length} onChange={paging.setPage} />}
    </div>
  );
}
