import { useState } from 'react';
import { formatNumber } from '../../../lib/format';
import { SubTabs } from '../../../ui/sub-tabs';
import type { ChunkRow } from '../services/ingestion-types';
import { overlapWordCount } from './chunk-overlap';
import { FitText } from './fit-text';
import { StructuredChunkText, hasTable } from './structured-chunk-text';
import { VectorPanel } from './vector-panel';

const SAMPLE_WORDS = 40;
// Below 1.0 on purpose: a chunk opens with up to 100 overlap tokens that may sit on the previous page.
const MATCH_THRESHOLD = 0.6;

function wordsOf(text: string): string[] {
  return text.split(/\s+/).filter(Boolean);
}

/**
 * Share (0-1) of the chunk's first words found in its start page's extracted text. Word overlap, not an exact
 * prefix: the pipeline reorders layout blocks, so a chunk may start with text that is mid-page in the raw text.
 */
export function pageMatchRatio(chunk: ChunkRow, pageText: string): number {
  const sample = wordsOf(chunk.content).slice(0, SAMPLE_WORDS);
  if (sample.length === 0) return 0;
  const pageWords = new Set(wordsOf(pageText));
  return sample.filter((word) => pageWords.has(word)).length / sample.length;
}

function ProofLine({ chunk, ratio }: { chunk: ChunkRow; ratio: number | null }) {
  const vector = chunk.has_embedding ? `vector stored (${formatNumber(chunk.embedding_dims)} dims)` : 'NO vector';
  const matches = ratio !== null && ratio >= MATCH_THRESHOLD;
  const proof =
    ratio === null
      ? 'checking page text…'
      : `${Math.round(ratio * 100)}% of words found on page ${chunk.start_page} ${matches ? '✓' : '✗'}`;
  const readable = chunk.text_quality.verdict === 'ok';
  const tone = (ratio !== null && !matches) || !chunk.has_embedding || chunk.text_quality.verdict === 'garbled' ? 'text-red-700' : readable ? 'text-emerald-700' : 'text-amber-700';
  const quality = readable ? 'text readable' : `text ${chunk.text_quality.verdict}: ${chunk.text_quality.reasons.join('; ')}`;
  return (
    <p className={`shrink-0 text-xs font-medium ${tone}`} title={quality}>
      {proof} · {vector} · {quality} · {formatNumber(chunk.token_count)} tokens
    </p>
  );
}

/** What the structuring step found for this chunk. It is stored beside the text and put in front of it when the vector is made. */
function StructureLine({ chunk }: { chunk: ChunkRow }) {
  const paragraphs = chunk.paragraph_numbers.length > 0 ? `paragraph ${chunk.paragraph_numbers.join(', ')}` : 'no numbered paragraph';
  const table = hasTable(chunk.content) ? ' · contains a table (shown as a table below)' : '';
  return (
    <p className="shrink-0 truncate text-xs text-slate-600" title={chunk.section_title ?? undefined}>
      Structure: section “{chunk.section_title ?? 'none'}” · {paragraphs}{table}
    </p>
  );
}

function OverlapNote({ chunk, previous, words }: { chunk: ChunkRow; previous: ChunkRow | null; words: number }) {
  if (!previous) return <p className="shrink-0 text-xs text-slate-600">First chunk: nothing before it, so no overlap.</p>;
  if (words === 0) {
    const newSection = previous.section_title !== chunk.section_title;
    return (
      <p className="shrink-0 rounded bg-slate-100 px-2 py-1 text-xs text-slate-700">
        {newSection
          ? `Starts a new section (${chunk.section_title ?? 'no title'}), so nothing is repeated from chunk #${previous.chunk_index}. This is by design: overlap is only added inside one section.`
          : `No text repeated from chunk #${previous.chunk_index}.`}
      </p>
    );
  }
  return (
    <p className="shrink-0 rounded bg-amber-100 px-2 py-1 text-xs font-medium text-amber-900">
      Highlighted: {words} words overlap with chunk #{previous.chunk_index} (repeated from its end)
    </p>
  );
}

type ChunkView = 'text' | 'vector';

interface ChunkComparePaneProps {
  chunk: ChunkRow;
  previous: ChunkRow | null;
  ratio: number | null;
}

/** One whole chunk (never paged) or its stored vector; the text view highlights the overlap with the chunk before. */
export function ChunkComparePane({ chunk, previous, ratio }: ChunkComparePaneProps) {
  const [view, setView] = useState<ChunkView>('text');
  const pages = chunk.end_page === chunk.start_page ? `${chunk.start_page}` : `${chunk.start_page}–${chunk.end_page}`;
  const overlap = previous ? overlapWordCount(previous.content, chunk.content) : 0;
  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <h3 className="shrink-0 truncate text-sm font-semibold text-slate-900">
        Chunk #{chunk.chunk_index} · pages {pages}
        {chunk.section_title && ` · ${chunk.section_title}`}
      </h3>
      <ProofLine chunk={chunk} ratio={ratio} />
      <StructureLine chunk={chunk} />
      <SubTabs
        label="Chunk view"
        value={view}
        onChange={setView}
        tabs={[
          { id: 'text', label: 'Chunk text', color: 'emerald' },
          { id: 'vector', label: 'Vector', color: 'violet' },
        ]}
      />
      {view === 'text' && <OverlapNote chunk={chunk} previous={previous} words={overlap} />}
      <div className="min-h-0 flex-1 overflow-hidden rounded-md border border-slate-200 p-3">
        {view === 'text' ? (
          hasTable(chunk.content) ? <StructuredChunkText text={chunk.content} /> : <FitText text={chunk.content} highlightWords={overlap} />
        ) : (
          <VectorPanel documentId={chunk.document_id} chunkId={chunk.id} />
        )}
      </div>
    </div>
  );
}
