import type { ReactNode } from 'react';
import { Button } from './button';

export function LoadingView({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex h-full min-h-24 items-center justify-center gap-3 text-slate-600">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-slate-300 border-t-blue-700" />
      <span>{label}</span>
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
