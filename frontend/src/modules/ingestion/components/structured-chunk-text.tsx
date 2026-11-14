type Group = { kind: 'text'; lines: string[] } | { kind: 'table'; rows: string[][] };

const NUMERIC_CELL = /^[\d\s.,/:\-–%()]+$/;
const MIN_PIPES_IN_TABLE_LINE = 2;
const MIN_TABLE_ROWS = 2;
const HEADER_SEARCH_ROWS = 4;

function isTableLine(line: string): boolean {
  return (line.match(/\|/g) ?? []).length >= MIN_PIPES_IN_TABLE_LINE;
}

/** "| a | | c |" -> ["a", "", "c"]: the outer bars are edges, the inner ones separate cells (empty cells stay). */
function cellsOf(line: string): string[] {
  const inner = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return inner.split('|').map((cell) => cell.trim());
}

/** Splits a chunk into paragraphs and tables, the way the pipeline wrote them (one table row per line). */
export function splitGroups(text: string): Group[] {
  const groups: Group[] = [];
  for (const line of text.split('\n')) {
    if (!line.trim()) continue;
    const last = groups[groups.length - 1];
    if (isTableLine(line)) {
      if (last?.kind === 'table') last.rows.push(cellsOf(line));
      else groups.push({ kind: 'table', rows: [cellsOf(line)] });
    } else if (last?.kind === 'text') {
      last.lines.push(line);
    } else {
      groups.push({ kind: 'text', lines: [line] });
    }
  }
  return groups;
}

export function hasTable(text: string): boolean {
  return splitGroups(text).some((group) => group.kind === 'table' && group.rows.length >= MIN_TABLE_ROWS);
}

/** Index of the row that names the columns: one of the top rows with 2+ filled cells that are mostly words. */
function headerIndex(rows: string[][]): number {
  return rows.slice(0, HEADER_SEARCH_ROWS).findIndex((row) => {
    const filled = row.filter(Boolean);
    return filled.length >= 2 && filled.filter((cell) => !NUMERIC_CELL.test(cell)).length * 2 >= filled.length;
  });
}

function TableView({ rows }: { rows: string[][] }) {
  const header = headerIndex(rows);
  return (
    <table className="mb-3 w-full border-collapse text-xs">
      <tbody>
        {rows.map((row, rowIndex) => (
          <tr key={rowIndex} className={rowIndex === header ? 'bg-slate-100 font-semibold' : ''}>
            {row.map((cell, cellIndex) => (
              <td key={cellIndex} className="border border-slate-300 px-1.5 py-1 align-top">{cell}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A chunk as the pipeline understood it: paragraphs as text, tables drawn as tables. Scrolls when it is long. */
export function StructuredChunkText({ text }: { text: string }) {
  return (
    <div className="h-full overflow-auto text-sm text-slate-800" tabIndex={0} aria-label="Chunk with its tables (scrollable)">
      {splitGroups(text).map((group, index) =>
        group.kind === 'table' ? (
          <TableView key={index} rows={group.rows} />
        ) : (
          <p key={index} className="mb-2 whitespace-pre-line">{group.lines.join('\n')}</p>
        ),
      )}
    </div>
  );
}
