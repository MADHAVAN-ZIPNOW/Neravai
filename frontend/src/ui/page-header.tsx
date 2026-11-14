import type { ReactNode } from 'react';

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}

/** One compact line: the page's name is already lit in the button row, so keep this short. */
export function PageHeader({ title, subtitle, actions }: PageHeaderProps) {
  return (
    <div className="mb-3 flex shrink-0 flex-wrap items-center justify-between gap-2">
      <div className="flex min-w-0 flex-wrap items-baseline gap-x-3">
        <h1 className="text-lg font-semibold text-slate-900">{title}</h1>
        {subtitle && <p className="hidden min-w-0 truncate text-sm text-slate-600 md:block">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}
