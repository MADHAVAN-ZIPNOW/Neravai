import { useEffect, useRef, type ReactNode } from 'react';

/** A small dialog (rename, share) with the same look as ConfirmDialog: dimmed backdrop, white card, Escape or a backdrop click closes it. */
export function DialogShell({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer: ReactNode }) {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseRef.current();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[1px]" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} onClick={(event) => event.stopPropagation()}
        className="w-full max-w-md rounded-xl border border-[#e1dfdd] bg-white p-6 shadow-xl">
        <h2 className="text-lg font-semibold text-[#242424]">{title}</h2>
        <div className="mt-3">{children}</div>
        <div className="mt-6 flex flex-wrap justify-end gap-2">{footer}</div>
      </div>
    </div>
  );
}

export function CancelButton({ label, onClick, disabled }: { label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled}
      className="min-h-10 rounded border border-[#d1d1d1] bg-white px-4 text-sm font-semibold text-[#242424] hover:bg-[#f5f5f5] disabled:text-[#bdbdbd]">
      {label}
    </button>
  );
}
