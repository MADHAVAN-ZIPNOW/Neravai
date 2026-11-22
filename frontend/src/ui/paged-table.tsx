import type { ReactNode } from 'react';
import { useElementSize } from '../hooks/use-element-size';
import { usePaging } from '../hooks/use-paging';
import { fitCount, ROW_HEIGHT, SCROLLBAR_ALLOWANCE, TABLE_HEAD_HEIGHT } from '../lib/layout';
import { PagerBar } from './pager';
import { Table, Td, Th } from './table';

export interface Column<T> {
  header: string;
  cell: (row: T) => ReactNode;
  clamp?: boolean;
  width?: string;
  className?: string;
}

interface TableViewProps<T> {
  label: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
}

/** Renders rows as given (no paging); the caller decides how many fit. */
export function TableView<T>({ label, columns, rows, rowKey }: TableViewProps<T>) {
  return (
    <Table label={label}>
      <thead>
        <tr>
          {columns.map((column) => (
            <Th key={column.header}>{column.header}</Th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-y divide-[#f3f2f1]">
        {rows.map((row) => (
          <tr key={rowKey(row)}>
            {columns.map((column) => (
              <Td key={column.header} clamp={column.clamp} width={column.width} className={column.className}>
                {column.cell(row)}
              </Td>
            ))}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

interface PagedTableProps<T> extends TableViewProps<T> {
  empty: ReactNode;
}

/** Fills its parent: shows as many rows as fit the measured height, the rest via Prev/Next. */
export function PagedTable<T>({ empty, ...table }: PagedTableProps<T>) {
  const area = useElementSize<HTMLDivElement>();
  const pageSize = fitCount(area.height, ROW_HEIGHT, TABLE_HEAD_HEIGHT + SCROLLBAR_ALLOWANCE);
  const paging = usePaging(table.rows.length, pageSize);
  const visible = table.rows.slice(paging.start, paging.start + pageSize);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden">
        {table.rows.length === 0 ? empty : pageSize > 0 && <TableView {...table} rows={visible} />}
      </div>
      <PagerBar page={paging.page} pageCount={paging.pageCount} total={table.rows.length} onChange={paging.setPage} />
    </div>
  );
}
