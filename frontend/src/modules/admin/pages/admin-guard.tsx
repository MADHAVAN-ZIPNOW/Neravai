import type { ReactNode } from 'react';
import { useRole } from '../../../hooks/role';
import { Card } from '../../../ui/card';

/** The server refuses non-admins anyway; this only shows a clear message instead of an empty page. */
export function AdminOnly({ children }: { children: ReactNode }) {
  const { isAdmin, role } = useRole();
  if (role === null) return null; // still asking /api/me
  if (!isAdmin) {
    return (
      <Card title="Admin only">
        <p className="text-sm text-[#616161]">This page is for the admin login.</p>
      </Card>
    );
  }
  return <>{children}</>;
}

export const inputClass =
  'min-h-9 w-full rounded border border-[#d1d1d1] bg-white px-3 text-sm text-[#242424] outline-none focus:border-[#0f6cbd] focus:ring-1 focus:ring-[#0f6cbd]';

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong';
}

/** One result line under the page title; green when it worked, red when not. */
export function Notice({ message }: { message: { kind: 'ok' | 'error'; text: string } | null }) {
  if (!message) return null;
  return (
    <p role="status" className={`shrink-0 rounded border px-3 py-1.5 text-sm ${message.kind === 'ok' ? 'border-[#bcdfbc] bg-[#f1faf1] text-[#0e700e]' : 'border-[#f1bbbb] bg-[#fdf3f4] text-[#a4262c]'}`}>
      {message.text}
    </p>
  );
}

/** Round coloured initial, the same colour every time for the same name. */
const AVATARS = ['#0f6cbd', '#107c10', '#5c2e91', '#ca5010', '#038387', '#a4262c', '#4f52b2', '#881798'];
export function Avatar({ name, size = 36 }: { name: string; size?: number }) {
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return (
    <span
      aria-hidden="true"
      className="inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-white"
      style={{ width: size, height: size, background: AVATARS[hash % AVATARS.length], fontSize: size * 0.42 }}
    >
      {(name || '?').slice(0, 1).toUpperCase()}
    </span>
  );
}

/** Previous / Next with the position, for the pages that must never scroll. */
export function Pager({ page, pages, total, onPage }: { page: number; pages: number; total: number; onPage: (page: number) => void }) {
  return (
    <div className="flex shrink-0 items-center justify-between gap-3 border-t border-[#f3f2f1] pt-2 text-sm text-[#616161]">
      <span>{total} in total</span>
      <div className="flex items-center gap-2">
        <button type="button" className="min-h-8 rounded border border-[#d1d1d1] bg-white px-3 font-semibold text-[#242424] hover:bg-[#f5f5f5] disabled:cursor-not-allowed disabled:text-[#bdbdbd]" disabled={page <= 0} onClick={() => onPage(page - 1)}>
          ‹ Previous
        </button>
        <span className="min-w-[72px] text-center">Page {Math.min(page + 1, pages)} of {pages}</span>
        <button type="button" className="min-h-8 rounded border border-[#d1d1d1] bg-white px-3 font-semibold text-[#242424] hover:bg-[#f5f5f5] disabled:cursor-not-allowed disabled:text-[#bdbdbd]" disabled={page + 1 >= pages} onClick={() => onPage(page + 1)}>
          Next ›
        </button>
      </div>
    </div>
  );
}
