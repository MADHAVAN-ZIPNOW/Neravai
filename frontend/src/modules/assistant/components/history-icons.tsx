import type { ReactNode } from 'react';

/** Small line icons for the history UI, drawn like the ones already in the chat rail (currentColor, 1.8 stroke). */
function Svg({ size = 16, children }: { size?: number; children: ReactNode }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {children}
    </svg>
  );
}

export const PlusIcon = () => <Svg><path d="M12 5v14M5 12h14" /></Svg>;
export const SearchIcon = () => <Svg><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2" /></Svg>;
export const PinIcon = ({ size }: { size?: number }) => <Svg size={size}><path d="m15 4 5 5-3 1-3.5 3.5.5 4-1.5 1.5L8 12l-5 5M9.5 8.5 14 4" /></Svg>;
export const MoreIcon = () => <Svg><circle cx="5" cy="12" r="1.2" fill="currentColor" /><circle cx="12" cy="12" r="1.2" fill="currentColor" /><circle cx="19" cy="12" r="1.2" fill="currentColor" /></Svg>;
export const EditIcon = () => <Svg><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="m13.5 6.5 4 4" /></Svg>;
export const ShareIcon = () => <Svg><circle cx="6" cy="12" r="2.3" /><circle cx="18" cy="6" r="2.3" /><circle cx="18" cy="18" r="2.3" /><path d="m8 11 8-4M8 13l8 4" /></Svg>;
export const TrashIcon = () => <Svg><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12.5h10L18 7M9 7V4.5h6V7" /></Svg>;
export const CloseIcon = () => <Svg><path d="M6 6l12 12M18 6 6 18" /></Svg>;
export const MenuIcon = () => <Svg size={18}><path d="M4 7h16M4 12h16M4 17h16" /></Svg>;
export const RailIcon = () => <Svg size={18}><rect x="3" y="4" width="18" height="16" rx="2.5" /><path d="M9 4v16" /></Svg>;
