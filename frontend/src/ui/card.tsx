import type { ReactNode } from 'react';

interface CardProps {
  title?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Fill the parent's height; the body gets the remaining space and never scrolls. */
  fill?: boolean;
}

/** A Fluent card: white, 8px corners, hairline border and a soft shadow; the title row is quiet and compact. */
export function Card({ title, actions, children, className = '', fill = false }: CardProps) {
  return (
    <section
      className={`rounded-lg border border-[#e1dfdd] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.06)] ${fill ? 'flex h-full min-h-0 flex-col' : ''} ${className}`}
    >
      {title && (
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#f3f2f1] px-4 py-2.5">
          <h2 className="text-[15px] font-semibold text-[#242424]">{title}</h2>
          {actions}
        </header>
      )}
      <div className={fill ? 'min-h-0 flex-1 overflow-hidden p-4' : 'p-4'}>{children}</div>
    </section>
  );
}
