import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { text } from '../../ask/labels';
import { H } from '../history-labels';
import { EditIcon, MoreIcon, PinIcon, ShareIcon, TrashIcon } from './history-icons';

export type ConversationAction = 'rename' | 'share' | 'pin' | 'delete';

const MENU_WIDTH = 188;
const ITEM = 'flex min-h-9 w-full items-center gap-2.5 px-3 text-left text-sm focus-visible:bg-[#f3f2f1] focus-visible:outline-none';

/**
 * The three-dot menu of one conversation: Rename, Share, Pin / Unpin, Delete. It is drawn in a portal at the button's position, because the
 * list around it hides overflow and would cut a normal dropdown off.
 */
export function ConversationMenu({ pinned, label, onAction, forceVisible }: {
  pinned: boolean; label: string; onAction: (action: ConversationAction) => void; forceVisible: boolean;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState<{ left: number; top: number }>({ left: 0, top: 0 });

  const close = useCallback((refocus: boolean) => {
    setOpen(false);
    if (refocus) button.current?.focus();
  }, []);

  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const box = button.current.getBoundingClientRect();
    const height = menu.current?.offsetHeight ?? 168;
    const left = Math.min(Math.max(8, box.right - MENU_WIDTH), window.innerWidth - MENU_WIDTH - 8);
    const below = box.bottom + 4;
    setPlace({ left, top: below + height > window.innerHeight - 8 ? Math.max(8, box.top - height - 4) : below });
    menu.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const outside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!menu.current?.contains(target) && !button.current?.contains(target)) close(false);
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        close(true);
      } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const items = [...(menu.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? [])];
        const at = items.indexOf(document.activeElement as HTMLButtonElement);
        items[(at + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
      }
    };
    const away = () => close(false); // the list moved or the window changed size: the menu would point at the wrong place
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', key, true);
    window.addEventListener('resize', away);
    window.addEventListener('scroll', away, true);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', key, true);
      window.removeEventListener('resize', away);
      window.removeEventListener('scroll', away, true);
    };
  }, [open, close]);

  const choose = (action: ConversationAction) => {
    close(false);
    onAction(action);
  };
  const entry = (action: ConversationAction, icon: ReactNode, name: string, danger = false) => (
    <button type="button" role="menuitem" onClick={() => choose(action)}
      className={`${ITEM} ${danger ? 'text-[#a4262c] hover:bg-[#fdf3f4]' : 'text-[#323130] hover:bg-[#f3f2f1]'}`}>
      <span className="flex w-4 justify-center">{icon}</span>
      <span className="flex-1">{name}</span>
    </button>
  );

  return (
    <>
      <button ref={button} type="button" aria-haspopup="menu" aria-expanded={open} aria-label={`${text(H.actions)}: ${label}`} title={text(H.actions)}
        onClick={(event) => { event.stopPropagation(); setOpen((value) => !value); }}
        className={`flex h-8 w-8 items-center justify-center rounded-md text-[#605e5c] hover:bg-[#e1dfdd] focus-visible:opacity-100 ${open || forceVisible ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-100'}`}>
        <MoreIcon />
      </button>
      {open && createPortal(
        <div ref={menu} role="menu" aria-label={text(H.actions)} style={{ left: place.left, top: place.top, width: MENU_WIDTH }}
          className="fixed z-[60] rounded-lg border border-[#e1dfdd] bg-white py-1 shadow-lg">
          {entry('rename', <EditIcon />, text(H.rename))}
          {entry('share', <ShareIcon />, text(H.share))}
          {entry('pin', <PinIcon />, text(pinned ? H.unpin : H.pin))}
          <div className="my-1 border-t border-[#edebe9]" role="separator" />
          {entry('delete', <TrashIcon />, text(H.delete), true)}
        </div>,
        document.body,
      )}
    </>
  );
}
