import type { ReactNode } from 'react';

interface CardProps {
  title?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Fill the parent's height; the body gets the remaining space and never scrolls. */
  fill?: boolean;
}

export function Card({ title, actions, children, className = '', fill = false }: CardProps) {
  return (
    <section
      className={`rounded-lg border border-slate-200 bg-white shadow-sm ${fill ? 'flex h-full min-h-0 flex-col' : ''} ${className}`}
    >
      {title && (
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          {actions}
        </header>
      )}
      <div className={fill ? 'min-h-0 flex-1 overflow-hidden p-4' : 'p-4'}>{children}</div>
    </section>
  );
}
