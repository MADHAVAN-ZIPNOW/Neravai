export type ButtonColor = 'blue' | 'emerald' | 'violet' | 'orange' | 'rose' | 'cyan' | 'indigo' | 'fuchsia';

/**
 * Microsoft Fluent look: every page and tab has its own colour as a small coloured icon tile; the selected one is filled
 * with the Microsoft logo blue (the same as the sidebar), the others are quiet text that tints on hover.
 * `active`/`tinted` are kept for older callers. Full class strings so Tailwind can see them.
 */
export const SELECTED = 'bg-[#00a4ef] text-white shadow-sm';
export const UNSELECTED = 'text-[#323130] hover:bg-[#f3f2f1]';

export const ICON_TILE: Record<ButtonColor, string> = {
  blue: 'bg-[#0f6cbd]', emerald: 'bg-[#107c10]', violet: 'bg-[#5c2e91]', orange: 'bg-[#ca5010]',
  rose: 'bg-[#c50f1f]', cyan: 'bg-[#038387]', indigo: 'bg-[#4f52b2]', fuchsia: 'bg-[#881798]',
};

export const BUTTON_COLORS: Record<ButtonColor, { active: string; tinted: string }> = Object.fromEntries(
  (Object.keys(ICON_TILE) as ButtonColor[]).map((color) => [color, { active: SELECTED, tinted: UNSELECTED }]),
) as Record<ButtonColor, { active: string; tinted: string }>;
