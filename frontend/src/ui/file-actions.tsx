import type { ReactNode } from 'react';

/** Small Office-style file-type marks for action buttons (Word blue, PDF red), as Microsoft 365 lists show them. */
export function WordMark() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden>
      <rect x="4" y="1.5" width="10.5" height="13" rx="1.5" fill="#cfe4fa" />
      <rect x="1.5" y="4" width="8" height="8" rx="1.2" fill="#185abd" />
      <path d="M3.2 6.2l.9 3.6.9-2.6.9 2.6.9-3.6" fill="none" stroke="#fff" strokeWidth="0.9" strokeLinejoin="round" />
    </svg>
  );
}

export function PdfMark() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden>
      <path d="M4 1.5h6.5l3.5 3.5v9.5H4z" fill="#fde7e9" stroke="#c50f1f" strokeWidth="1" strokeLinejoin="round" />
      <rect x="1.5" y="7.5" width="9" height="5" rx="1" fill="#c50f1f" />
      <text x="6" y="11.4" textAnchor="middle" fontSize="3.6" fontWeight="700" fill="#fff" fontFamily="Segoe UI, sans-serif">PDF</text>
    </svg>
  );
}

export function ChatMark() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="#0f6cbd" strokeWidth="1.4" strokeLinejoin="round" aria-hidden>
      <path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z" />
    </svg>
  );
}

export function RefreshMark() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden>
      <path d="M13 8a5 5 0 1 1-1.5-3.6M13 2.5v3h-3" />
    </svg>
  );
}

interface ActionProps {
  icon: ReactNode;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  /** Text read by screen readers and shown as a tooltip, e.g. "Download petition #9 as Word". */
  title: string;
}

/** A quiet Fluent "subtle" button: icon + short label, grey hover, no colour block. */
export function SubtleAction({ icon, label, onClick, disabled = false, title }: ActionProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={title}
      aria-label={title}
      className="inline-flex h-8 items-center gap-1.5 rounded px-2 text-[13px] font-semibold text-[#242424] transition-colors hover:bg-[#f5f5f5] active:bg-[#e0e0e0] disabled:cursor-not-allowed disabled:opacity-40"
    >
      {icon}
      {label}
    </button>
  );
}
