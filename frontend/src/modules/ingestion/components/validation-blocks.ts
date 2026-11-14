import { formatLabel, formatNumber } from '../../../lib/format';
import type { ValidationAcceptance, ValidationResults } from '../services/ingestion-types';

export type Tone = 'pass' | 'review' | 'fail' | 'pending';

export interface DetailRow {
  label: string;
  value?: string;
  tone?: Tone;
}

export interface ValidationBlock {
  key: string;
  title: string;
  tone: Tone;
  summary: string;
  detailsTitle?: string;
  details?: DetailRow[];
}

function count(n: number, word: string): string {
  return `${formatNumber(n)} ${word}${n === 1 ? '' : 's'}`;
}

function pageList(pages: number[]): string {
  return pages.join(', ');
}

function detailText(details: ValidationAcceptance['tests'][number]['details']): string | undefined {
  if (details === null) return undefined;
  if (typeof details === 'string') return details;
  return Object.entries(details)
    .map(([key, value]) => `${formatLabel(key)}: ${typeof value === 'object' ? JSON.stringify(value) : String(value)}`)
    .join('; ');
}

function fileBlock({ file_validation: file }: ValidationResults): ValidationBlock {
  const detail = file.detail ? `: ${file.detail}` : '';
  if (file.status === 'valid') return { key: 'file', title: 'File validation', tone: 'pass', summary: `File is valid (${file.file_type})` };
  if (file.status === 'quarantine') return { key: 'file', title: 'File validation', tone: 'fail', summary: `File was quarantined${detail}` };
  return { key: 'file', title: 'File validation', tone: 'fail', summary: `File validation failed${detail}` };
}

function duplicateBlock({ duplicate_check: dup }: ValidationResults): ValidationBlock {
  const base = { key: 'duplicate', title: 'Duplicate check' };
  if (dup.status === 'pending') return { ...base, tone: 'pending', summary: 'Waiting for the duplicate check' };
  if (dup.status === 'passed') return { ...base, tone: 'pass', summary: 'No duplicate found' };
  const original = dup.duplicate_of ? `"${dup.duplicate_of.file_name}" (document ${dup.duplicate_of.document_id})` : 'an existing document';
  return { ...base, tone: 'review', summary: `Duplicate of ${original}${dup.detail ? `. ${dup.detail}` : ''}` };
}

function pageMappingBlock({ page_mapping: map }: ValidationResults): ValidationBlock {
  const base = { key: 'pages', title: 'Page mapping' };
  const summary = `Page mapping: expected ${formatNumber(map.expected)}, processed ${formatNumber(map.processed)}`;
  if (map.status === 'ok') return { ...base, tone: 'pass', summary };
  return {
    ...base,
    tone: 'fail',
    summary: `${summary}${map.missing.length > 0 ? ` — ${count(map.missing.length, 'page')} missing` : ''}`,
    detailsTitle: 'Missing pages',
    details: map.missing.map((page) => ({ label: `Page ${page}`, value: 'missing', tone: 'fail' as const })),
  };
}

const OCR_ROW_TONES: Record<string, Tone | undefined> = {
  ACCEPTED: 'pass',
  APPROVED: 'pass',
  REVIEW: 'review',
  NEEDS_REVIEW: 'review',
  OCR_FAILED: 'fail',
};

function ocrBlock({ ocr }: ValidationResults): ValidationBlock {
  const counts = ocr.status_counts;
  const needsReview = counts.NEEDS_REVIEW ?? 0;
  const failed = counts.OCR_FAILED ?? 0;
  const pending = counts.PENDING ?? 0;
  const parts = [count(ocr.ocr_pages, 'page')];
  if (ocr.avg_confidence !== null) parts.push(`avg confidence ${ocr.avg_confidence.toFixed(2)}`);
  if (needsReview > 0) parts.push(`${formatNumber(needsReview)} needs review`);
  if (failed > 0) parts.push(`${formatNumber(failed)} failed`);
  if (pending > 0) parts.push(`${formatNumber(pending)} pending`);

  const summary =
    ocr.ocr_pages === 0
      ? `OCR not needed: ${count(ocr.native_pages, 'page')} read as native text`
      : `OCR: ${parts.join(', ')}`;
  const rows: DetailRow[] = [
    { label: 'Native text pages', value: formatNumber(ocr.native_pages) },
    { label: 'OCR pages', value: formatNumber(ocr.ocr_pages) },
    ...Object.entries(counts)
      .filter(([, value]) => (value ?? 0) > 0)
      .map(([key, value]) => ({ label: formatLabel(key), value: formatNumber(value ?? 0), tone: OCR_ROW_TONES[key] })),
  ];
  const tone: Tone = failed > 0 ? 'fail' : ocr.status === 'needs_review' ? 'review' : 'pass';
  return { key: 'ocr', title: 'OCR', tone, summary, detailsTitle: 'Page counts by OCR status', details: rows };
}

function tamilBlock({ tamil_sanity: tamil }: ValidationResults): ValidationBlock {
  const base = { key: 'tamil', title: 'Tamil text check' };
  if (tamil.status === 'passed') return { ...base, tone: 'pass', summary: 'Tamil text looks sane on every page' };
  return {
    ...base,
    tone: 'review',
    summary: `${count(tamil.pages.length, 'page')} need a Tamil text check`,
    detailsTitle: 'Pages to check',
    details: tamil.pages.map((page) => ({ label: `Page ${page.page_number}`, value: page.reason, tone: 'review' as const })),
  };
}

function sectionBlock({ section_detection: found }: ValidationResults): ValidationBlock {
  const base = { key: 'sections', title: 'Section detection' };
  if (found.sections.length === 0 && found.headings === 0) {
    return { ...base, tone: 'pending', summary: 'No sections detected yet' };
  }
  return {
    ...base,
    tone: 'pass',
    summary: `${count(found.headings, 'heading')}, ${count(found.annexures, 'annexure')}, ${count(found.sections.length, 'section')} detected`,
    detailsTitle: 'Detected sections',
    details: found.sections.map((section) => ({
      label: `${formatLabel(section.kind)}: ${section.title}`,
      value: count(section.blocks, 'block'),
    })),
  };
}

function tableBlock({ table_validation: tables }: ValidationResults): ValidationBlock {
  const base = { key: 'tables', title: 'Table validation' };
  if (tables.status === 'none') return { ...base, tone: 'pass', summary: 'No tables in this document' };
  if (tables.status === 'ok') return { ...base, tone: 'pass', summary: `${count(tables.tables, 'table')} extracted cleanly` };
  return {
    ...base,
    tone: 'review',
    summary: `${count(tables.tables, 'table')}; pages ${pageList(tables.needs_review_pages)} need review`,
    detailsTitle: 'Pages with tables to review',
    details: tables.needs_review_pages.map((page) => ({ label: `Page ${page}`, value: 'table needs review', tone: 'review' as const })),
  };
}

function chunkBlock({ chunk_validation: c }: ValidationResults): ValidationBlock {
  const base = { key: 'chunks', title: 'Chunk validation' };
  const details: DetailRow[] = [
    { label: 'Chunks', value: formatNumber(c.chunks) },
    { label: 'Embedded', value: formatNumber(c.embedded), tone: c.embedded === c.chunks ? 'pass' : 'fail' },
    { label: 'Tokens (min / avg / max)', value: `${c.min_tokens} / ${Math.round(c.avg_tokens)} / ${c.max_tokens}` },
    { label: 'Token limit', value: formatNumber(c.token_limit) },
    { label: 'Over the limit', value: formatNumber(c.over_limit), tone: c.over_limit > 0 ? 'fail' : 'pass' },
    { label: 'Too short', value: formatNumber(c.short), tone: c.short > 0 ? 'review' : 'pass' },
    { label: 'Duplicates', value: formatNumber(c.duplicates), tone: c.duplicates > 0 ? 'fail' : 'pass' },
  ];
  const common = { ...base, detailsTitle: 'Chunk statistics', details };
  if (c.chunks === 0) return { ...common, tone: 'pending', summary: 'No chunks created yet' };
  if (c.status === 'ok') {
    return {
      ...common,
      tone: 'pass',
      summary: `${count(c.chunks, 'chunk')}, ${c.min_tokens}–${c.max_tokens} tokens (avg ${Math.round(c.avg_tokens)}), limit ${formatNumber(c.token_limit)}`,
    };
  }
  const problems = [
    c.over_limit > 0 ? `${formatNumber(c.over_limit)} over the token limit` : '',
    c.short > 0 ? `${formatNumber(c.short)} too short` : '',
    c.duplicates > 0 ? `${formatNumber(c.duplicates)} duplicate` : '',
    c.embedded < c.chunks ? `${formatNumber(c.chunks - c.embedded)} not embedded` : '',
  ].filter(Boolean);
  return { ...common, tone: 'fail', summary: `${count(c.chunks, 'chunk')}: ${problems.join(', ') || 'a chunk check failed'}` };
}

function embeddingBlock({ embedding_validation: e }: ValidationResults): ValidationBlock {
  const base = { key: 'embeddings', title: 'Embeddings' };
  const summary = `Embeddings: expected ${formatNumber(e.expected)}, stored ${formatNumber(e.stored)}`;
  if (e.status === 'mismatch') return { ...base, tone: 'fail', summary: `${summary} — they do not match` };
  if (e.expected === 0) return { ...base, tone: 'pending', summary: 'No embeddings expected yet' };
  return { ...base, tone: 'pass', summary };
}

function pgvectorBlock({ pgvector_insert: p }: ValidationResults): ValidationBlock {
  const base = { key: 'pgvector', title: 'pgvector insert' };
  if (p.status === 'pending') return { ...base, tone: 'pending', summary: 'Waiting to insert vectors' };
  if (p.status === 'failed') return { ...base, tone: 'fail', summary: 'Vector insert failed' };
  if (p.status === 'no_chunks') return { ...base, tone: 'review', summary: 'No chunks to insert' };
  const index = p.index_valid ? 'index is valid' : 'index is NOT valid';
  return { ...base, tone: p.index_valid ? 'pass' : 'review', summary: `${count(p.inserted, 'vector')} inserted, ${index}` };
}

function acceptanceBlock({ acceptance }: ValidationResults): ValidationBlock {
  const base = { key: 'acceptance', title: 'Acceptance tests' };
  const passed = acceptance.tests.filter((test) => test.passed).length;
  const total = acceptance.tests.length;
  const tone: Tone = { passed: 'pass', warnings: 'review', failed: 'fail', pending: 'pending' }[acceptance.status] as Tone;
  const summary = total === 0 ? 'Acceptance tests have not run yet' : `${passed} of ${total} tests passed`;
  return {
    ...base,
    tone,
    summary,
    detailsTitle: 'All tests',
    details: acceptance.tests.map((test) => ({
      label: formatLabel(test.name),
      value: `${test.passed ? 'Passed' : 'Failed'}${detailText(test.details) ? ` — ${detailText(test.details)}` : ''}`,
      tone: test.passed ? ('pass' as const) : ('fail' as const),
    })),
  };
}

function rollbackBlock({ rollback }: ValidationResults): ValidationBlock {
  const base = { key: 'rollback', title: 'Rollback and version status' };
  const active = rollback.active_version_number !== null ? ` Version ${rollback.active_version_number} remains active.` : '';
  if (rollback.status === 'NOT_NEEDED') {
    return { ...base, tone: 'pass', summary: `${rollback.summary || 'No rollback needed.'}${rollback.summary.includes('active') ? '' : active}` };
  }
  const tone: Tone = rollback.status === 'ROLLED_BACK' ? 'review' : 'fail';
  return { ...base, tone, summary: `${rollback.summary || formatLabel(rollback.status)}${rollback.summary.includes('active') ? '' : active}` };
}

/** The 12 blocks in on-screen order: file, duplicate, pages, OCR, Tamil, sections, tables, chunks, embeddings, pgvector, acceptance, rollback. */
export function buildValidationBlocks(results: ValidationResults): ValidationBlock[] {
  return [
    fileBlock(results),
    duplicateBlock(results),
    pageMappingBlock(results),
    ocrBlock(results),
    tamilBlock(results),
    sectionBlock(results),
    tableBlock(results),
    chunkBlock(results),
    embeddingBlock(results),
    pgvectorBlock(results),
    acceptanceBlock(results),
    rollbackBlock(results),
  ];
}
