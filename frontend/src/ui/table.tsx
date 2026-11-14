import type { ReactNode, TdHTMLAttributes } from 'react';

/** Fixed-height rows (see lib/layout) so the number of rows that fit can be computed. */
export function Table({ children, label }: { children: ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto overflow-y-hidden">
      <table
        aria-label={label}
        className="min-w-full divide-y divide-slate-200 text-left text-sm [&_tbody_tr]:h-14 [&_thead_th]:h-10"
      >
        {children}
      </table>
    </div>
  );
}

export function Th({ children }: { children?: ReactNode }) {
  return (
    <th scope="col" className="whitespace-nowrap px-3 font-medium text-slate-600">
      {children}
    </th>
  );
}

interface TdProps extends TdHTMLAttributes<HTMLTableCellElement> {
  /** Clip long text to two lines (full text stays in a tooltip where the caller sets one). */
  clamp?: boolean;
  /** Tailwind width class for clamped columns, e.g. "w-64". */
  width?: string;
}

export function Td({ children, className = '', clamp = false, width = '', ...rest }: TdProps) {
  return (
    <td className={`px-3 py-1 align-middle text-slate-800 ${clamp ? '' : `${width} ${className}`}`} {...rest}>
      {clamp ? <div className={`line-clamp-2 break-words ${width} ${className}`}>{children}</div> : children}
    </td>
  );
}
