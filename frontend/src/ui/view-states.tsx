import type { ReactNode } from 'react';
import { Button } from './button';

/** The Microsoft Fluent spinner (light track, brand-blue arc that grows and shrinks as it turns). */
export function Spinner({ size = 28 }: { size?: number }) {
  return (
    <svg className="fluent-spinner shrink-0" width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <circle cx="16" cy="16" r="13" fill="none" stroke="#e0e0e0" strokeWidth="3" />
      <circle className="arc" cx="16" cy="16" r="13" fill="none" stroke="#0f6cbd" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function LoadingView({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex h-full min-h-24 flex-col items-center justify-center gap-2.5 text-[13px] text-[#424242]">
      <Spinner />
      <span>{label}</span>
    </div>
  );
}

/** Grey shimmering blocks in the shape of the content, shown while it loads (Fluent skeleton). */
export function Skeleton({ className = '' }: { className?: string }) {
  return <div aria-hidden className={`fluent-skeleton ${className}`} />;
}

/** A row of metric-tile skeletons, the same size as the real tiles. */
export function TileSkeletons({ count = 5 }: { count?: number }) {
  return (
    <div role="status" aria-label="Loading" className="grid grid-cols-2 gap-3 md:grid-cols-5">
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="rounded-lg border border-[#e1dfdd] bg-white p-3">
          <Skeleton className="h-3 w-2/3" />
          <Skeleton className="mt-3 h-7 w-1/2" />
          <Skeleton className="mt-2 h-2.5 w-5/6" />
        </div>
      ))}
    </div>
  );
}

interface ErrorViewProps {
  message: string;
  onRetry?: () => void;
}

export function ErrorView({ message, onRetry }: ErrorViewProps) {
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-800">
      <p className="font-medium">Could not load this data</p>
      <p className="mt-1 line-clamp-3 break-words text-sm" title={message}>
        {message}
      </p>
      {onRetry && (
        <Button variant="secondary" className="mt-3" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function EmptyView({ title, hint }: { title: string; hint?: ReactNode }) {
  return (
    <div className="flex h-full min-h-24 flex-col items-center justify-center px-4 text-center text-slate-600">
      <p className="font-medium text-slate-800">{title}</p>
      {hint && <p className="mt-1 text-sm">{hint}</p>}
    </div>
  );
}

/** The Fluent progress bar: a thin track, filled to `value` (0-100), or a moving segment when the amount is unknown. */
export function ProgressBar({ value, label }: { value?: number; label: string }) {
  const known = value !== undefined;
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={known ? Math.round(value) : undefined}
      className={`h-1 w-full overflow-hidden rounded-full bg-[#e0e0e0] ${known ? '' : 'fluent-bar'}`}>
      {known && <div className="h-full rounded-full bg-[#0f6cbd] transition-all duration-500" style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />}
    </div>
  );
}
