import { useEffect, useRef, useState } from 'react';

interface AccountMenuProps {
  username: string;
  role: string | null;
  onSignOut: () => void;
}

/** Microsoft 365 style account control: a round avatar with the user's initial; it opens a small card with name, role and Sign out. */
export function AccountMenu({ username, role, onSignOut }: AccountMenuProps) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const initial = (username.trim()[0] ?? '?').toUpperCase();

  useEffect(() => {
    if (!open) return undefined;
    const close = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account: ${username}`}
        title={username}
        className={`flex h-8 items-center gap-2 rounded-full py-0.5 pl-0.5 pr-2.5 text-[13px] font-medium text-[#201f1e] transition hover:bg-[#f3f2f1] ${open ? 'bg-[#f3f2f1]' : ''}`}
      >
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-[#0f6cbd] text-xs font-semibold text-white">{initial}</span>
        <span className="max-w-[10rem] truncate">{username}</span>
        <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden className="text-[#605e5c]"><path d="M2 3.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-10 z-30 w-64 overflow-hidden rounded-xl border border-[#e1dfdd] bg-white shadow-[0_8px_24px_rgba(0,0,0,0.14)]">
          <div className="flex items-center gap-3 px-4 py-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#0f6cbd] text-base font-semibold text-white">{initial}</span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-[#201f1e]">{username}</p>
              {role && <p className="truncate text-xs capitalize text-[#605e5c]">{role}</p>}
            </div>
          </div>
          <button
            type="button"
            role="menuitem"
            onClick={onSignOut}
            className="flex w-full items-center gap-2 border-t border-[#edebe9] px-4 py-2.5 text-left text-sm text-[#323130] hover:bg-[#f3f2f1]"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />
            </svg>
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}
